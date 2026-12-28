# Price tracker

Reads product prices from several online shops, keeps every price it has seen, and makes one Excel file that shows a shop owner where their own prices stand.

**This is a sample project, not client work.** The three shops, the products and all prices are made up, and the shops run on your own computer.

![The first sheet of the report](docs/today.png)

![Your prices beside three shops](docs/compare.png)

You can open the finished example without running anything: [docs/price-report-sample.xlsx](docs/price-report-sample.xlsx).

## What the Excel file shows

| Sheet | What it's for |
|---|---|
| Today | Which of your products are cheaper elsewhere, how each shop's check went, and a chart of the biggest price drop |
| Compare | Your price beside every shop, in your currency. Change your price or the exchange rate and it recalculates |
| Changes | Price drops and rises, products that sold out or came back, new and removed products |
| Check these | Everything the program would have had to guess, with the reason |
| History | Every usable price, day by day |
| Prices | Today's prices as each shop shows them |
| Chart data, Settings | The numbers behind the chart, the exchange rates and the rules in plain words |

## Try it

You need Python 3.11 or newer.

```
python -m venv .venv
.venv\Scripts\activate          (on Mac or Linux: source .venv/bin/activate)
python -m pip install -r requirements.txt
python -m price_tracker demo
```

The demo plays seven days in a few seconds and writes `output/price-report.xlsx`. To look at the made-up shops yourself, run `python -m demo_shop.server` and open http://127.0.0.1:8765/.

## Three kinds of shop pages

| Demo shop | How its pages work |
|---|---|
| Northside | Product cards over several pages, barcodes in the code, old and new prices side by side |
| Europa | One long table, prices like `1.299,00 €`, German stock wording, no barcodes |
| Mill Lane | Links to product pages, with the price in the product data (JSON-LD) meant for search engines |

A shop is a few lines in [config.toml](config.toml), so adding one with ordinary pages needs no new code.

## What happens when something is wrong

- **A price can be read two ways, or not at all:** it is left out and listed on "Check these", with the text from the page.
- **A price jumps by more than half:** it is held back until a second check shows the same price. A mug at $2.30 instead of $23.00 won't look like a rival's offer.
- **Names are similar but not the same:** the program suggests a match and leaves the decision to you, in [matches.csv](matches.csv). Sizes always count, so a 600 ml kettle is never compared with a 1 litre one.
- **A page or a whole shop is down:** the others carry on. Products there are marked "Not read", not "gone".
- **A shop changes its layout:** the check says that no products were found and that the layout has probably changed.
- **You run it twice on one day:** nothing doubles.

## Polite by design

It follows each shop's robots.txt, opens one page at a time, waits at least one second between pages on the internet, and stops at a page limit. Before you point it at a real shop, read that shop's terms and ask if you're not sure. Where a shop offers a data feed or an API, use that instead.

## How it's built

| File | Job |
|---|---|
| `spider.py` | Opens pages with Scrapy and copies the text |
| `cleaning.py` | Turns text into prices, stock and comparable names |
| `checking.py` | Matches products, handles repeats, holds back strange prices |
| `history.py` | Saves everything in one SQLite file |
| `changes.py` | Finds what changed since the last check |
| `report.py` | Writes the Excel file, formulas included |

For a daily check, let Windows Task Scheduler or cron run `python -m price_tracker check`. It ends with code 1 when a shop wasn't fully read, so a scheduler can notice.

## Tests

```
python -m pip install -r requirements-dev.txt
python -m pytest
```

The tests cover the price styles, the matching rules, and full runs against the demo shops with broken pages, a shop that is down and a changed layout. If LibreOffice is installed, one more test recalculates every formula and compares the results.

## Limits

- It has only been run against the demo shops, not against a real one.
- Pages that build their prices with JavaScript, or need a sign-in, need extra work.
- Exchange rates are typed in, not downloaded.
- Delivery costs and tax differences between countries are not worked out.
