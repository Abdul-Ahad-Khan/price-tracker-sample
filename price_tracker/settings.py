"""Reads config.toml, the owner's price list and the matches decided by hand."""
import csv
import tomllib
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit


class SettingsError(Exception):
    """Something in the settings needs fixing. The message says what."""


@dataclass
class Shop:
    name: str
    start_url: str
    currency: str
    decimal_mark: str = "."
    fields: dict = field(default_factory=dict)
    product_pages: str = ""


@dataclass
class Product:
    code: str
    name: str
    barcode: str
    cents: int


@dataclass
class Settings:
    home_currency: str
    products: list[Product]
    matches: dict
    database: Path
    report: Path
    rules: dict
    crawl: dict
    rates: dict[str, Decimal]
    shops: list[Shop]


RULES = {"drop_percent": 5, "hold_percent": 50, "same_percent": 1, "expected_percent": 60}
CRAWL = {"delay_seconds": 1, "max_pages": 200, "user_agent": "price-tracker-sample/1.0"}


def load(path) -> Settings:
    path = Path(path)
    if not path.exists():
        raise SettingsError(f"I can't find the settings file {path}.")
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise SettingsError(f"{path.name} has a typing mistake: {error}") from error

    folder = path.parent
    try:
        home = raw["home_currency"]
        rates = {code: Decimal(str(rate)) for code, rate in raw.get("rates", {}).items()}
        rates[home] = Decimal(1)
        settings = Settings(
            home_currency=home,
            products=load_products(folder / raw["my_prices"]),
            matches=load_matches(folder / raw["matches"]) if raw.get("matches") else {},
            database=folder / raw["database"],
            report=folder / raw["report"],
            rules=RULES | raw.get("rules", {}),
            crawl=CRAWL | raw.get("crawl", {}),
            rates=rates,
            shops=[Shop(**shop) for shop in raw["shops"]],
        )
    except KeyError as error:
        raise SettingsError(f"{path.name} is missing the line {error}.") from error
    except TypeError as error:
        raise SettingsError(f"A shop in {path.name} has a missing or unknown line: {error}") from error
    check(settings)
    return settings


def check(settings: Settings) -> None:
    names = [shop.name for shop in settings.shops]
    if not names:
        raise SettingsError("There are no shops in the settings.")
    if len(set(names)) != len(names):
        raise SettingsError("Two shops have the same name.")
    for shop in settings.shops:
        if urlsplit(shop.start_url).scheme not in ("http", "https"):
            raise SettingsError(f"{shop.name}: start_url must begin with http:// or https://.")
        if shop.currency not in settings.rates:
            raise SettingsError(f"{shop.name}: there is no rate for {shop.currency}.")
        if shop.decimal_mark not in (".", ","):
            raise SettingsError(f'{shop.name}: decimal_mark must be "." or ",".')
        if not shop.product_pages and not {"item", "name", "price"} <= shop.fields.keys():
            raise SettingsError(f"{shop.name}: fields needs item, name and price.")
    codes = {product.code for product in settings.products}
    for (shop, name), code in settings.matches.items():
        if code != "none" and code not in codes:
            raise SettingsError(f"The matches file sends '{name}' to {code}, which is not in your price list.")


def load_products(path: Path) -> list[Product]:
    products, seen = [], set()
    for line, row in read_csv(path, ["code", "name", "barcode", "my_price"]):
        try:
            price = Decimal(row["my_price"])
            if not price.is_finite() or price <= 0:
                raise ValueError
        except (ArithmeticError, ValueError):
            raise SettingsError(f"{path.name}, line {line}: '{row['my_price']}' is not a price.") from None
        for value in filter(None, (row["code"], row["barcode"])):
            if value in seen:
                raise SettingsError(f"{path.name}, line {line}: {value} is there twice.")
            seen.add(value)
        products.append(Product(row["code"], row["name"], row["barcode"], round(price * 100)))
    if not products:
        raise SettingsError(f"{path.name} has no products in it.")
    return products


def load_matches(path: Path) -> dict:
    return {(row["shop"], row["their_name"].casefold()): row["my_code"]
            for _, row in read_csv(path, ["shop", "their_name", "my_code"])}


def read_csv(path: Path, columns: list[str]):
    if not path.exists():
        raise SettingsError(f"I can't find {path}.")
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        missing = [column for column in columns if column not in (reader.fieldnames or [])]
        if missing:
            raise SettingsError(f"{path.name} is missing the column {', '.join(missing)}.")
        for row in reader:
            yield reader.line_num, {column: (row[column] or "").strip() for column in columns}
