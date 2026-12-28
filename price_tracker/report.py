"""Writes the Excel report.

Every formula is written together with its result, so the numbers also show in
phone and mail previews, which don't calculate. The tests check that a
spreadsheet program works out the same results.
"""
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import xlsxwriter
from xlsxwriter.utility import xl_col_to_name, xl_rowcol_to_cell as cell

from .changes import find_changes
from .history import History
from .settings import Settings

STATUS = {"ok": "Read in full", "partial": "Partly read", "failed": "Not read"}
STOCK = {"in": "In stock", "out": "Out of stock", "unknown": "Not clear"}
LINE_COLOURS = ("#257DE0", "#F47230", "#00B894", "#F2A600", "#EE7FAC", "#008A17", "#6A4CE2", "#EC4647")


def write_report(settings: Settings, history: History) -> dict:
    """Makes the workbook for history.day and returns the headline numbers."""
    path = Path(settings.report)
    path.parent.mkdir(parents=True, exist_ok=True)
    report = Report(settings, history, path)
    report.write()
    return report.headline


class Report:
    def __init__(self, settings: Settings, history: History, path: Path):
        self.settings, self.history = settings, history
        self.shops = [shop.name for shop in settings.shops]
        self.status = {shop: history.status(history.day, shop) for shop in self.shops}
        self.changes = find_changes(history, self.shops)
        self.days = [day for day in history.days() if day <= history.day]
        self.book = xlsxwriter.Workbook(str(path))
        self.styles = {}
        self.headline = {}

    def write(self) -> None:
        names = ("Today", "Compare", "Changes", "Check these", "History", "Prices", "Chart data", "Settings")
        self.sheets = {name: self.book.add_worksheet(name) for name in names}
        for sheet in self.sheets.values():
            sheet.hide_gridlines(2)
            sheet.set_landscape()
            sheet.set_paper(9)
            sheet.fit_to_pages(1, 0)
        # Settings and Prices come first, because the other sheets point at them.
        self.settings_sheet()
        self.prices_sheet()
        self.compare_sheet()
        self.changes_sheet()
        self.problems_sheet()
        self.history_sheet()
        chart = self.chart_sheet()
        self.today_sheet(chart)
        self.sheets["Today"].activate()
        self.book.close()

    # ---- small helpers ----

    def style(self, **options):
        key = tuple(sorted(options.items()))
        if key not in self.styles:
            self.styles[key] = self.book.add_format({"font_name": "Arial", "font_size": 10, "valign": "vcenter"} | options)
        return self.styles[key]

    def heading(self, sheet, title, line):
        sheet.set_row(0, 26)
        sheet.write_string(0, 0, title, self.style(bold=True, font_size=16))
        sheet.write_string(1, 0, line, self.style(font_color="#666666"))

    def columns(self, sheet, row, titles_and_widths, numbers=()):
        """The dark heading row. Headings above numbers sit on the right, like the numbers."""
        sheet.set_row(row, 32)
        sheet.set_default_row(18)
        for column, (title, width) in enumerate(titles_and_widths):
            sheet.set_column(column, column, width, self.style())
            sheet.write_string(row, column, title, self.style(bold=True, font_color="#FFFFFF", bg_color="#1F3A4D", text_wrap=True,
                                                              **({"align": "right"} if column in numbers else {"indent": 1})))

    def text(self, sheet, row, column, value, **options):
        """Always stored as text: a product name that starts with = must not run as a formula."""
        indent = {} if "align" in options else {"indent": 1}
        sheet.write_string(row, column, str(value or ""), self.style(**(indent | options)))

    def link(self, sheet, row, column, url):
        if url and url.startswith(("http://", "https://")) and len(url) < 2000:
            sheet.write_url(row, column, url, self.style(font_color="#1A5FB4", underline=1, indent=1), "Open page")

    def money(self, cents) -> float:
        return float(Decimal(cents) / 100)

    def in_home_money(self, cents, currency) -> float:
        amount = Decimal(cents) / 100 * self.settings.rates[currency]
        return float(amount.quantize(Decimal("0.01"), ROUND_HALF_UP))

    # ---- sheets ----

    def settings_sheet(self):
        sheet, home = self.sheets["Settings"], self.settings.home_currency
        self.heading(sheet, "Settings", "Blue numbers can be changed here. The Compare and Today sheets follow at once.")
        self.columns(sheet, 3, [("Currency", 34), (f"Worth in {home}", 14), ("", 60)], numbers=(1,))
        self.rate_row = {}
        for row, (currency, rate) in enumerate(self.settings.rates.items(), start=4):
            self.rate_row[currency] = row
            self.text(sheet, row, 0, currency)
            sheet.write_number(row, 1, float(rate), self.style(num_format="0.0000", font_color="#0000FF"))
            self.text(sheet, row, 2, "Your own currency, keep this at 1" if currency == home else "Rate typed into config.toml")
        row += 2
        self.text(sheet, row, 0, "Prices this close count as the same")
        sheet.write_number(row, 1, self.settings.rules["same_percent"] / 100, self.style(num_format="0.0%", font_color="#0000FF"))
        self.same = f"Settings!{cell(row, 1, True, True)}"
        rules = self.settings.rules
        lines = [
            "How the numbers work",
            "Lowest price: the lowest price among shops that have the product in stock.",
            f"Price held back: a price that jumps more than {rules['hold_percent']}% is not used until a second check shows the same price.",
            "Not read: the shop or the page could not be read that day. It doesn't mean the product is gone.",
            "Not sold: the shop was read, and nothing there matches the product.",
            "Unclear match: a similar name is never matched by guessing. Add your decision to matches.csv.",
            "Prices are the ones shown on the page. Delivery and tax differences between countries are not worked out.",
        ]
        for offset, line in enumerate(lines, start=2):
            self.text(sheet, row + offset, 0, line, bold=offset == 2)

    def prices_sheet(self):
        """One line per product and shop today. The Compare sheet looks its prices up here."""
        sheet, home = self.sheets["Prices"], self.settings.home_currency
        self.heading(sheet, "Prices read today", "Every price as the shop shows it, and the same price in your currency.")
        self.columns(sheet, 3, [("Shop", 18), ("Your code", 10), ("Name at the shop", 40), ("Price", 12), ("Currency", 10),
                                (f"Price in {home}", 13), ("Stock", 13), ("Used in Compare", 16), ("Page", 11), ("Lookup", 26)], numbers=(3, 5, 7))
        self.lookup, row = {}, 4
        for shop in self.shops:
            listed = self.history.rows(self.history.day, shop)
            for price in listed:
                self.price_row(sheet, row, shop, price)
                row += 1
            for price in listed:        # better than "Not sold" while nobody has decided
                if price["maybe"] and (price["maybe"], shop) not in self.lookup:
                    self.text(sheet, row, 0, shop)
                    self.text(sheet, row, 1, price["maybe"])
                    self.text(sheet, row, 2, f"Perhaps: {price['name']}", italic=True)
                    self.used(sheet, row, shop, price["maybe"], "Unclear match")
                    row += 1
            done = {code for code, name in self.lookup if name == shop}
            for code in self.missing_codes(shop, done):
                self.text(sheet, row, 0, shop)
                self.text(sheet, row, 1, code)
                self.used(sheet, row, shop, code, "Not read")
                row += 1
        self.last_price_row = max(row - 1, 4)
        sheet.freeze_panes(4, 0)
        sheet.autofilter(3, 0, self.last_price_row, 9)

    def price_row(self, sheet, row, shop, price):
        for column, value in enumerate((shop, price["code"], price["name"])):
            self.text(sheet, row, column, value)
        self.text(sheet, row, 4, price["currency"])
        self.text(sheet, row, 6, STOCK[price["stock"]])
        self.link(sheet, row, 8, price["url"])
        if price["cents"] is None:
            self.used(sheet, row, shop, price["code"], "Not read")
            return
        sheet.write_number(row, 3, self.money(price["cents"]), self.style(num_format="#,##0.00"))
        home_price = self.in_home_money(price["cents"], price["currency"])
        rate = f"Settings!{cell(self.rate_row[price['currency']], 1, True, True)}"
        money = self.style(num_format="#,##0.00")
        sheet.write_formula(row, 5, f"=ROUND({cell(row, 3)}*{rate},2)", money, home_price)
        if not price["code"]:
            self.used(sheet, row, shop, None, "Not in your list")
        elif price["held"]:
            self.used(sheet, row, shop, price["code"], "Held back")
        elif price["stock"] != "in":
            self.used(sheet, row, shop, price["code"], STOCK[price["stock"]])
        else:
            sheet.write_formula(row, 7, f"={cell(row, 5)}", money, home_price)
            self.remember(sheet, row, shop, price["code"], home_price)

    def used(self, sheet, row, shop, code, word):
        self.text(sheet, row, 7, word, font_color="#666666", align="right")
        self.remember(sheet, row, shop, code, word)

    def remember(self, sheet, row, shop, code, value):
        if code:
            self.text(sheet, row, 9, f"{code}|{shop}", font_color="#999999")
            self.lookup[code, shop] = value

    def missing_codes(self, shop, listed):
        """Products we can't say anything about, because the shop wasn't fully read."""
        status = self.status[shop]
        if status and status["status"] == "ok":
            return []
        known = {row["code"] for row in self.history.last_good_keys(shop).values()}
        everything = {product.code for product in self.settings.products}
        return sorted((known & everything if known else everything) - listed)

    def compare_sheet(self):
        sheet, home, count = self.sheets["Compare"], self.settings.home_currency, len(self.shops)
        self.heading(sheet, "Your prices beside the other shops", f"All prices in {home}. Change your own price in the blue column to try it out.")
        first, last = 3, 2 + count
        lowest, where, gap, share, result = range(last + 1, last + 6)
        self.columns(sheet, 3, [("Code", 9), ("Product", 34), ("Your price", 11)] + [(shop, 16) for shop in self.shops]
                     + [("Lowest price", 11), ("Where", 17), ("You are dearer by", 11), ("In %", 9), ("Result", 20)],
                     numbers=(2, *range(first, lowest + 1), gap, share))
        money = self.style(num_format="#,##0.00")
        signed = self.style(num_format="#,##0.00;-#,##0.00;0.00")
        keys = f"Prices!$J$5:$J${self.last_price_row + 1}"
        values = f"Prices!$H$5:$H${self.last_price_row + 1}"
        self.compared = {}
        for row, product in enumerate(self.settings.products, start=4):
            self.text(sheet, row, 0, product.code)
            self.text(sheet, row, 1, product.name)
            mine = self.money(product.cents)
            sheet.write_number(row, 2, mine, self.style(num_format="#,##0.00", font_color="#0000FF"))
            offers = {}
            for column, shop in enumerate(self.shops, start=first):
                value = self.lookup.get((product.code, shop), "Not sold")
                look = f'MATCH({cell(row, 0, False, True)}&"|"&{cell(3, column, True)},{keys},0)'
                sheet.write_formula(row, column, f'=IFERROR(INDEX({values},{look}),"Not sold")',
                                    self.style(num_format="#,##0.00", align="right"), value)
                if not isinstance(value, str):
                    offers[shop] = value
            prices = f"{cell(row, first, False, True)}:{cell(row, last, False, True)}"
            best = min(offers.values()) if offers else ""
            shop = next((name for name in offers if offers[name] == best), "")
            dearer = round(mine - best, 2) if offers else ""
            percent = dearer / best if offers else ""
            word = self.result_word(percent)
            low, by, part = cell(row, lowest), cell(row, gap), cell(row, share)
            sheet.write_formula(row, lowest, f'=IF(COUNT({prices})=0,"",MIN({prices}))', money, best)
            headers = f"{cell(3, first, True, True)}:{cell(3, last, True, True)}"
            sheet.write_formula(row, where, f'=IF({low}="","",INDEX({headers},MATCH({low},{prices},0)))', self.style(indent=1), shop)
            sheet.write_formula(row, gap, f'=IF({low}="","",ROUND({cell(row, 2)}-{low},2))', signed, dearer)
            sheet.write_formula(row, share, f'=IF({low}="","",{by}/{low})', self.style(num_format="0.0%"), percent)
            sheet.write_formula(row, result, f'=IF({low}="","Nothing to compare",IF(ABS({part})<={self.same},"About the same",'
                                             f'IF({part}>0,"Cheaper elsewhere","You are cheapest")))', self.style(indent=1), word)
            self.compared[product.code] = {"row": row, "percent": percent, "word": word, "shop": shop,
                                           "values": (product.name, mine, best, shop, dearer, percent)}
        end = 3 + len(self.settings.products)
        self.result_range = f"Compare!{cell(4, result, True, True)}:{cell(end, result, True, True)}"
        self.compare_columns = [xl_col_to_name(column) for column in (1, 2, lowest, where, gap, share)]
        for word, colour, ink in (("Cheaper elsewhere", "#FBE0DD", "#8E1B12"), ("You are cheapest", "#DDF0E3", "#155B2B")):
            sheet.conditional_format(4, result, end, result, {"type": "cell", "criteria": "==", "value": f'"{word}"',
                                     "format": self.book.add_format({"bg_color": colour, "font_color": ink})})
        sheet.conditional_format(4, first, end, last, {"type": "formula", "criteria": f"=ISTEXT({cell(4, first)})",
                                 "format": self.book.add_format({"font_color": "#767676", "italic": True})})
        sheet.freeze_panes(4, 2)
        sheet.autofilter(3, 0, end, result)

    def result_word(self, percent):
        if percent == "":
            return "Nothing to compare"
        if abs(percent) <= self.settings.rules["same_percent"] / 100:
            return "About the same"
        return "Cheaper elsewhere" if percent > 0 else "You are cheapest"

    def changes_sheet(self):
        sheet = self.sheets["Changes"]
        self.heading(sheet, "What changed since the check before", "Prices are in each shop's own currency.")
        self.columns(sheet, 3, [("Change", 18), ("Shop", 18), ("Your code", 10), ("Product", 38), ("Before", 12), ("Now", 12),
                                ("Change in %", 12), ("Currency", 11)], numbers=(4, 5, 6))
        money = self.style(num_format="#,##0.00")
        for row, change in enumerate(self.changes, start=4):
            for column, value in enumerate((change.what, change.shop, change.code, self.our_name(change.code) or change.name)):
                self.text(sheet, row, column, value)
            for column, cents in ((4, change.before), (5, change.after)):
                if cents:
                    sheet.write_number(row, column, self.money(cents), money)
            if change.percent is not None:
                before, now = cell(row, 4), cell(row, 5)
                sheet.write_formula(row, 6, f"=({now}-{before})/{before}", self.style(num_format="+0.0%;-0.0%;0.0%"), change.percent)
            self.text(sheet, row, 7, change.currency)
        if not self.changes:
            self.text(sheet, 4, 0, "Nothing changed." if len(self.days) > 1 else "This was the first check. Changes show from the next one.")
        sheet.freeze_panes(4, 0)

    def our_name(self, code):
        return next((product.name for product in self.settings.products if product.code == code), "")

    def problems_sheet(self):
        sheet = self.sheets["Check these"]
        self.problems = self.history.problems(self.history.day)
        self.heading(sheet, "Things for a person to check", "Nothing on this list was guessed. The Why column has the reason.")
        self.columns(sheet, 3, [("What", 18), ("Shop", 18), ("Product", 38), ("Why", 78), ("Page", 11)])
        for row, problem in enumerate(self.problems, start=4):
            for column, name in enumerate(("what", "shop", "product", "why")):
                self.text(sheet, row, column, problem[name])
            self.link(sheet, row, 4, problem["url"])
        if not self.problems:
            self.text(sheet, 4, 0, "Nothing to check.")
        sheet.freeze_panes(4, 0)

    def history_sheet(self):
        sheet = self.sheets["History"]
        self.heading(sheet, "Price history", "Each shop's own currency. An empty cell means that no price could be used that day.")
        self.shown_days = self.days[-60:]
        self.columns(sheet, 3, [("Shop", 18), ("Your code", 10), ("Product", 36), ("Currency", 10)] + [("", 10)] * len(self.shown_days))
        head = self.style(bold=True, font_color="#FFFFFF", bg_color="#1F3A4D", num_format="d mmm", align="right")
        for column, day in enumerate(self.shown_days, start=4):
            sheet.write_datetime(3, column, date.fromisoformat(day), head)
        self.history_row, row = {}, 4
        for shop in self.settings.shops:
            by_code = {}
            for column, day in enumerate(self.shown_days, start=4):
                for price in self.history.rows(day, shop.name):
                    if price["code"] and price["cents"] and not price["held"]:
                        by_code.setdefault(price["code"], {})[column] = price["cents"]
            for product in self.settings.products:
                if product.code not in by_code:
                    continue
                for column, value in enumerate((shop.name, product.code, product.name, shop.currency)):
                    self.text(sheet, row, column, value)
                for column, cents in by_code[product.code].items():
                    sheet.write_number(row, column, self.money(cents), self.style(num_format="#,##0.00"))
                self.history_row[product.code, shop.name] = (row, by_code[product.code], shop.currency)
                row += 1
        sheet.freeze_panes(4, 4)

    def chart_sheet(self):
        """Price lines for the product that fell the most today, in the home currency."""
        sheet, home = self.sheets["Chart data"], self.settings.home_currency
        drops = [change for change in self.changes if change.what == "Price down" and change.code]
        code = min(drops, key=lambda change: change.percent).code if drops else self.settings.products[0].code
        product = next(item for item in self.settings.products if item.code == code)
        self.heading(sheet, product.name, f"The numbers behind the chart on the first sheet, in {home}.")
        shops = [shop for shop in self.shops if (code, shop) in self.history_row]
        self.columns(sheet, 3, [("Day", 12)] + [(shop, 17) for shop in shops] + [("Your price now", 15)], numbers=range(1, len(shops) + 2))
        money, end = self.style(num_format="#,##0.00"), 3 + len(self.shown_days)
        for row, day in enumerate(self.shown_days, start=4):
            sheet.write_datetime(row, 0, date.fromisoformat(day), self.style(num_format="d mmm", align="left"))
            for column, shop in enumerate(shops, start=1):
                source, prices, currency = self.history_row[code, shop]
                if row in prices:      # the first day is row 5 here and the fifth column there
                    rate = f"Settings!{cell(self.rate_row[currency], 1, True, True)}"
                    sheet.write_formula(row, column, f"=ROUND(History!{cell(source, row)}*{rate},2)", money,
                                        self.in_home_money(prices[row], currency))
            source = self.compared[code]["row"]
            sheet.write_formula(row, len(shops) + 1, f"=Compare!{cell(source, 2, True, True)}", money, self.money(product.cents))
        if len(self.shown_days) < 2 or not shops:
            return None

        chart = self.book.add_chart({"type": "line"})
        font = {"name": "Arial", "size": 9, "color": "#666666"}
        for column in range(1, len(shops) + 2):
            mine = column > len(shops)
            colour = "#444444" if mine else LINE_COLOURS[self.shops.index(shops[column - 1]) % len(LINE_COLOURS)]
            line = {"color": colour, "width": 2} | ({"dash_type": "dash"} if mine else {})
            marker = {"type": "none"} if mine else {"type": "circle", "size": 6, "fill": {"color": colour}, "border": {"color": "#FFFFFF"}}
            chart.add_series({"name": ["Chart data", 3, column], "categories": ["Chart data", 4, 0, end, 0],
                              "values": ["Chart data", 4, column, end, column], "line": line, "marker": marker})
        chart.show_blanks_as("gap")
        chart.set_title({"name": f"{product.name}, price in {home}", "overlay": False,
                         "name_font": {"name": "Arial", "size": 11, "bold": True, "color": "#191919"}})
        chart.set_legend({"position": "bottom", "font": font})
        chart.set_x_axis({"num_font": font, "num_format": "d mmm", "text_axis": True, "line": {"color": "#BBBBBB"}})
        chart.set_y_axis({"num_font": font, "num_format": "#,##0", "major_gridlines": {"visible": True, "line": {"color": "#E6E6E6"}},
                          "line": {"none": True}, **self.axis_range(shops, code, product)})
        chart.set_chartarea({"border": {"none": True}})
        chart.set_size({"width": 850, "height": 290})
        return chart

    def axis_range(self, shops, code, product):
        """A line chart may start above zero. Leave a little room around the lines."""
        values = [self.money(product.cents)]
        for shop in shops:
            _, prices, currency = self.history_row[code, shop]
            values += [self.in_home_money(cents, currency) for cents in prices.values()]
        step = max(1, round((max(values) - min(values)) / 5))
        return {"min": max(0, int(min(values) // step - 1) * step), "max": int(max(values) // step + 2) * step, "major_unit": step}

    def today_sheet(self, chart):
        sheet, home = self.sheets["Today"], self.settings.home_currency
        day = date.fromisoformat(self.history.day)
        self.heading(sheet, f"Price check, {day.day} {day:%B %Y}", f"Your {len(self.settings.products)} products compared with "
                                                                  f"{len(self.shops)} shops. All prices in {home}.")
        for column, width in enumerate((37, 14, 14, 20, 14, 14)):
            sheet.set_column(column, column, width, self.style())
        sheet.set_portrait()
        sheet.fit_to_pages(1, 1)
        sheet.set_default_row(18)
        self.tiles(sheet)

        self.text(sheet, 6, 0, "Cheaper elsewhere, biggest difference first", bold=True, font_size=12, indent=0)
        sheet.set_row(7, 32)
        head = dict(bold=True, font_color="#FFFFFF", bg_color="#1F3A4D", text_wrap=True)
        for column, title in enumerate(("Product", "Your price", "Lowest price", "Where", "You are dearer by", "In %")):
            self.text(sheet, 7, column, title, **head, **({"align": "right"} if column in (1, 2, 4, 5) else {}))
        dearer = sorted((item for item in self.compared.values() if item["word"] == "Cheaper elsewhere"),
                        key=lambda item: -item["percent"])[:8]
        formats = [self.style(indent=1), *[self.style(num_format="#,##0.00")] * 2, self.style(indent=1),
                   self.style(num_format="#,##0.00"), self.style(num_format="0.0%")]
        row = 8
        for item in dearer:
            for column, letter in enumerate(self.compare_columns):
                sheet.write_formula(row, column, f"=Compare!${letter}${item['row'] + 1}", formats[column], item["values"][column])
            row += 1
        if not dearer:
            self.text(sheet, row, 0, "No shop is cheaper than you today.")
            row += 1

        row += 1
        self.text(sheet, row, 0, "The shops today", bold=True, font_size=12, indent=0)
        for column, title in enumerate(("Shop", "Result", "Prices read", "What happened", "", "")):
            self.text(sheet, row + 1, column, title, **head, **({"align": "right"} if column == 2 else {}))
        row += 2
        for shop in self.shops:
            status = self.status[shop]
            listed = self.history.rows(self.history.day, shop)
            self.text(sheet, row, 0, shop)
            word = STATUS[status["status"]] if status else "Not checked"
            self.text(sheet, row, 1, word, bold=word != "Read in full")
            sheet.write_number(row, 2, sum(price["cents"] is not None for price in listed), self.style(num_format="0"))
            self.text(sheet, row, 3, status["note"] if status else "")
            row += 1
        if chart:
            sheet.insert_chart(row + 1, 0, chart, {"object_position": 2,
                               "description": "Line chart of one product's price at each shop, day by day"})

    def tiles(self, sheet):
        drop = self.settings.rules["drop_percent"] / 100
        drops = sum(change.what == "Price down" and change.code is not None and change.percent <= -drop for change in self.changes)
        gone = sum(change.what == "Out of stock" and change.code is not None for change in self.changes)
        cheaper = sum(item["word"] == "Cheaper elsewhere" for item in self.compared.values())
        self.headline = {"cheaper elsewhere": cheaper, "price drops": drops, "newly out of stock": gone, "to check": len(self.problems)}
        big = self.style(bold=True, font_size=20, align="left", indent=1, bg_color="#EEF3F6")
        small = self.style(font_color="#555555", bg_color="#EEF3F6", text_wrap=True, valign="top", align="left", indent=1)
        sheet.set_row(3, 30)
        sheet.set_row(4, 30)
        codes, last = "Changes!$C$5:$C${0}", max(4 + len(self.changes), 5)
        codes = codes.format(last)
        tiles = [
            (0, f'=COUNTIF({self.result_range},"Cheaper elsewhere")', cheaper, "of your products are cheaper elsewhere"),
            (1, f'=COUNTIFS(Changes!$A$5:$A${last},"Price down",{codes},"?*",Changes!$G$5:$G${last},"<=-{drop}")', drops,
             f"price drops of {drop:.0%} or more"),
            (3, f'=COUNTIFS(Changes!$A$5:$A${last},"Out of stock",{codes},"?*")', gone, "newly out of stock elsewhere"),
            (4, f"=COUNTA('Check these'!$B$5:$B${max(4 + len(self.problems), 5)})", len(self.problems), "things for you to check"),
        ]
        for column in range(6):
            sheet.write_blank(3, column, None, big)
            sheet.write_blank(4, column, None, small)
        for column, formula, value, label in tiles:
            sheet.write_formula(3, column, formula, big, value)
            if column in (1, 4):
                sheet.merge_range(4, column, 4, column + 1, label, small)
            else:
                sheet.write_string(4, column, label, small)
