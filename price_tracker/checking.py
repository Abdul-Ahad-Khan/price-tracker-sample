"""Decides what each listing is and whether its price can be trusted."""
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from .cleaning import Unreadable, name_key, read_price, read_stock, tidy_name
from .settings import Settings, Shop
from .spider import Found

ALIKE = 0.75


@dataclass
class Row:
    """One product at one shop on one day."""
    key: str
    code: str | None
    name: str
    cents: int | None          # None: listed, but the price could not be read
    stock: str
    url: str
    held: bool = False
    maybe: str | None = None   # the owner's product it might be, for a person to decide


@dataclass
class Checked:
    status: str = "ok"          # ok, partial or failed
    note: str = ""
    pages: int = 0
    rows: list[Row] = field(default_factory=list)
    problems: list[tuple[str, str, str, str]] = field(default_factory=list)   # what, product, why, url


def match(listing: dict, shop: Shop, settings: Settings) -> tuple[str | None, str, str | None]:
    """The owner's product code. When a person should decide: no code, the reason and the likely code."""
    decided = settings.matches.get((shop.name, tidy_name(listing["name"]).casefold()))
    if decided:
        return (None if decided == "none" else decided), "", None

    barcode, key = listing["barcode"], name_key(listing["name"])
    by_name = [product for product in settings.products if name_key(product.name) == key]
    if barcode:
        for product in settings.products:
            if product.barcode == barcode:
                return product.code, "", None
        if by_name and by_name[0].barcode:
            return None, f"Same name as {by_name[0].code}, but another barcode", by_name[0].code
    if len(by_name) == 1:
        return by_name[0].code, "", None

    close = [(SequenceMatcher(None, key, name_key(product.name)).ratio(), product) for product in settings.products]
    score, best = max(close, key=lambda pair: pair[0])
    if score >= ALIKE:
        return None, f"Might be {best.code}, {best.name}", best.code
    return None, "", None


def check_shop(shop: Shop, found: Found, settings: Settings, history) -> Checked:
    result = Checked(pages=found.pages)
    for url in found.skipped_pages:
        result.problems.append(("Page skipped", "", "The shop's robots.txt asks programs not to open it", url))
    for url, reason in found.failed_pages:
        result.problems.append(("Page not read", "", reason, url))

    # JSON-LD always writes 1234.50, whatever the page itself shows.
    decimal_mark = "." if shop.product_pages else shop.decimal_mark
    nameless = [listing["url"] for listing in found.listings if not tidy_name(listing["name"])]
    if nameless:
        result.problems.append(("Product skipped", "", f"{len(nameless)} without a name", nameless[0]))

    rows: dict[str, Row] = {}
    for listing in found.listings:
        name = tidy_name(listing["name"])
        if not name:
            continue
        code, doubt, maybe = match(listing, shop, settings)
        if doubt:
            result.problems.append(("Unclear match", name, doubt, listing["url"]))
        stock = read_stock(listing["stock"])
        try:
            cents = read_price(listing["price"], shop.currency, decimal_mark)
        except Unreadable as reason:
            shown = f' (page shows "{listing["price"][:60]}")' if listing["price"] else ""
            result.problems.append(("Price not read", name, f"{reason}{shown}", listing["url"]))
            cents = None
        if stock == "unknown":
            result.problems.append(("Stock not clear", name, f'Page shows "{listing["stock"][:60]}"', listing["url"]))
        row = Row(code or name_key(name), code, name, cents, stock, listing["url"], maybe=maybe)
        rows[row.key] = better(rows[row.key], row, result) if row.key in rows else row

    result.rows = list(rows.values())
    for row in result.rows:
        hold_if_strange(row, shop, settings, history, result)
    set_status(result, found, len(history.last_good_keys(shop.name)), settings.rules["expected_percent"])
    return result


def better(one: Row, two: Row, result: Checked) -> Row:
    """Listed twice: keep the cheapest one that can be bought. Say so if they differ."""
    if (one.cents, one.stock) == (two.cents, two.stock):
        return one
    best, other = sorted((one, two), key=lambda row: (row.cents is None, row.stock != "in", row.cents or 0))
    if other.cents is None:     # already on the list as "Price not read"
        return best
    result.problems.append(("Listed twice", best.name,
                            f"Kept {best.cents / 100:,.2f}, not {other.cents / 100:,.2f}", best.url))
    return best


def hold_if_strange(row: Row, shop: Shop, settings: Settings, history, result: Checked) -> None:
    """A price that jumps too far waits for a second check that shows the same price."""
    trusted = history.last_trusted(shop.name, row.key)
    if row.cents is None or trusted is None or change_percent(trusted["cents"], row.cents) <= settings.rules["hold_percent"]:
        return
    latest = history.latest(shop.name, row.key)
    if latest["held"] and change_percent(latest["cents"], row.cents) <= settings.rules["same_percent"]:
        return
    row.held = True
    result.problems.append(("Price held back", row.name,
                            f"It went from {trusted['cents'] / 100:,.2f} to {row.cents / 100:,.2f}. "
                            "Used only if the next check shows it too", row.url))


def change_percent(before: int, after: int) -> float:
    return abs(after - before) * 100 / before


def set_status(result: Checked, found: Found, before: int, expected_percent: int) -> None:
    if not found.listings:
        result.status = "failed"
        if found.failed_pages:
            result.note = found.failed_pages[0][1]
        elif found.skipped_pages:
            result.note = "The shop asks programs not to read it"
        else:
            result.note = "The page opened but no products were found. Its layout has probably changed"
    elif all(row.cents is None for row in result.rows):
        result.status, result.note = "failed", "Products were found, but not their prices. The layout has probably changed"
    elif found.failed_pages:
        count = len(found.failed_pages)
        result.status, result.note = "partial", f"{count} page{'s' if count > 1 else ''} could not be read"
    elif len(result.rows) * 100 < before * expected_percent:
        result.status = "partial"
        result.note = f"Products read: {len(result.rows)}, last time: {before}"
