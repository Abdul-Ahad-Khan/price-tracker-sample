"""Turns the text on a shop's page into values that can be compared.

The rule everywhere: if a text can be read in two ways, refuse it and say why.
"""
import re
from decimal import Decimal

SYMBOLS = {"$": "USD", "€": "EUR", "£": "GBP"}
CODES = ("USD", "EUR", "GBP")

OUT_OF_STOCK = ("out of stock", "outofstock", "sold out", "soldout", "unavailable", "ausverkauft",
                "nicht auf lager", "discontinued")
IN_STOCK = ("in stock", "instock", "available", "auf lager", "limitedavailability", "left")

UNITS = {"ml": ("ml", 1), "cl": ("ml", 10), "l": ("ml", 1000), "litre": ("ml", 1000), "liter": ("ml", 1000),
         "g": ("g", 1), "kg": ("g", 1000), "mm": ("mm", 1), "cm": ("mm", 10)}
SIZE = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*(ml|cl|litre|liter|l|kg|g|mm|cm)\b")
FILLER = {"new", "sale", "the", "with", "and", "of", "for", "a"}
BADGE = re.compile(r"^\s*(?:(?:new|sale)\s*[!:]\s*)+", re.IGNORECASE)


class Unreadable(ValueError):
    """The text is not a price that can be trusted. The message says why."""


def read_price(text: str, currency: str, decimal_mark: str) -> int:
    """'1.299,00 €' becomes 129900 cents."""
    shown = " ".join((text or "").split())
    if not shown:
        raise Unreadable("No price on the page")
    found = {code for symbol, code in SYMBOLS.items() if symbol in shown}
    found |= {code for code in CODES if re.search(rf"\b{code}\b", shown, re.IGNORECASE)}
    if found - {currency}:
        raise Unreadable(f"Price is in {', '.join(sorted(found))}, but this shop is set to {currency}")
    if "%" in shown:
        raise Unreadable("This is a percentage, not a price")

    numbers = [part.rstrip(" .,'") for part in re.findall(r"[0-9][0-9.,' ]*", shown)]
    if not numbers:
        raise Unreadable("No number in the price")
    if len(numbers) > 1:
        raise Unreadable("More than one number in the price")

    thousands = "." if decimal_mark == "," else ","
    pattern = (rf"(?:[0-9]+|[0-9]{{1,3}}(?:[{re.escape(thousands)}' ][0-9]{{3}})+)"
               rf"(?:{re.escape(decimal_mark)}[0-9]{{1,2}})?")
    if not re.fullmatch(pattern, numbers[0]):
        raise Unreadable("The number is not written the way this shop usually writes it")
    plain = re.sub(rf"[{re.escape(thousands)}' ]", "", numbers[0]).replace(decimal_mark, ".")
    cents = int(Decimal(plain) * 100)
    if cents == 0:
        raise Unreadable("The price is zero")
    return cents


def read_stock(text: str | None) -> str:
    """'in', 'out', or 'unknown' when the wording is new."""
    shown = " ".join((text or "").casefold().split())
    if any(word in shown for word in OUT_OF_STOCK):
        return "out"
    if any(word in shown for word in IN_STOCK):
        return "in"
    return "unknown"


def tidy_name(text: str) -> str:
    """'  SALE! PELL  TRAVEL MUG ' becomes 'Pell Travel Mug'."""
    name = BADGE.sub("", " ".join((text or "").split()))
    return name.title() if name.isupper() else name


def name_key(name: str) -> str:
    """The same key for 'Kettle, Gooseneck (1000ml)' and 'Gooseneck Kettle 1 L'.

    Word order, capitals and punctuation don't matter. Sizes do, in one unit.
    """
    text = SIZE.sub(same_unit, tidy_name(name).casefold())
    words = re.findall(r"[^\W_]+(?:\.\d+)?", text)
    return " ".join(sorted(set(words) - FILLER))


def same_unit(size: re.Match) -> str:
    unit, factor = UNITS[size[2]]
    amount = Decimal(size[1].replace(",", ".")) * factor
    return f" {format(amount.normalize(), 'f')}{unit} "
