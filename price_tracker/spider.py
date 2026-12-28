"""Opens the shops' pages and copies out the text. Nothing is interpreted here."""
import json
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import scrapy
from scrapy.crawler import CrawlerProcess
from scrapy.exceptions import IgnoreRequest
from scrapy.spidermiddlewares.httperror import HttpError

from .settings import Settings, Shop

LOCAL = ("127.0.0.1", "localhost")


@dataclass
class Found:
    """What one shop's pages gave us, still as text."""
    listings: list[dict] = field(default_factory=list)
    failed_pages: list[tuple[str, str]] = field(default_factory=list)
    skipped_pages: list[str] = field(default_factory=list)
    pages: int = 0


class ShopSpider(scrapy.Spider):
    name = "shop"

    def __init__(self, shop: Shop, found: Found, max_pages: int, **kwargs):
        super().__init__(**kwargs)
        self.shop, self.found, self.max_pages = shop, found, max_pages
        self.allowed_domains = [urlsplit(shop.start_url).hostname]
        self.asked = 0

    async def start(self):
        yield self.open(self.shop.start_url, self.read_list)

    def open(self, url, callback):
        self.asked += 1
        if self.asked == self.max_pages + 1:
            self.found.failed_pages.append((url, f"Stopped at the limit of {self.max_pages} pages"))
        if self.asked > self.max_pages:
            return None
        return scrapy.Request(url, callback=callback, errback=self.page_failed)

    def read_list(self, response):
        self.found.pages += 1
        if self.shop.product_pages:
            links = response.css(self.shop.product_pages).getall()
            for link in dict.fromkeys(links):
                yield self.open(response.urljoin(link), self.read_product_page)
        else:
            fields = self.shop.fields
            for item in response.css(fields["item"]):
                listing = {name: self.text(item, fields.get(name))
                           for name in ("name", "price", "stock", "barcode", "link")}
                listing["url"] = response.urljoin(listing.pop("link") or "")
                self.found.listings.append(listing)
        next_page = self.shop.fields.get("next")
        if next_page and (link := response.css(next_page).get()):
            yield self.open(response.urljoin(link), self.read_list)

    def read_product_page(self, response):
        self.found.pages += 1
        product = product_data(response)
        if product is None:
            self.found.failed_pages.append((response.url, "No product data on the page"))
            return
        offer = product.get("offers") or {}
        if isinstance(offer, list):
            offer = offer[0] if len(offer) == 1 else {}
        price = offer.get("price")
        self.found.listings.append({
            "name": str(product.get("name") or ""),
            "price": "" if price is None else f"{price} {offer.get('priceCurrency') or ''}",
            "stock": str(offer.get("availability") or ""),
            "barcode": str(product.get("gtin13") or product.get("gtin") or ""),
            "url": response.url,
        })

    @staticmethod
    def text(item, selector):
        """All matching text in one piece, so two prices are never mistaken for one."""
        return " ".join(part.strip() for part in item.css(selector).getall()).strip() if selector else ""

    def page_failed(self, failure):
        url = failure.request.url
        if failure.check(HttpError):
            reason = f"The page answered with error {failure.value.response.status}"
        elif failure.check(IgnoreRequest):
            self.found.skipped_pages.append(url)
            return
        else:
            reason = f"The page did not open ({failure.type.__name__})"
        self.found.failed_pages.append((url, reason))


def product_data(response) -> dict | None:
    """The first Product in the page's JSON-LD blocks, if there is one."""
    for block in response.css('script[type="application/ld+json"]::text').getall():
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        entries = data if isinstance(data, list) else [data]
        for entry in list(entries):
            if isinstance(entry, dict):
                entries = entries + (entry.get("@graph") or [])
        for entry in entries:
            if isinstance(entry, dict) and entry.get("@type") in ("Product", ["Product"]):
                return entry
    return None


def polite_delay(shop: Shop, wanted: float) -> float:
    """At least one second between pages, unless the shop runs on this computer."""
    return wanted if urlsplit(shop.start_url).hostname in LOCAL else max(1.0, wanted)


def visit(settings: Settings) -> dict[str, Found]:
    """Reads every shop once. Scrapy can only be started once per program run."""
    process = CrawlerProcess({
        "ROBOTSTXT_OBEY": True,
        "USER_AGENT": settings.crawl["user_agent"],
        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
        "RETRY_TIMES": 2,
        "DOWNLOAD_TIMEOUT": 20,
        "COOKIES_ENABLED": False,
        "TELNETCONSOLE_ENABLED": False,
        "LOG_LEVEL": "CRITICAL",
    })
    results = {}
    for shop in settings.shops:
        delay = polite_delay(shop, settings.crawl["delay_seconds"])
        spider = type("ShopSpider", (ShopSpider,), {"custom_settings": {"DOWNLOAD_DELAY": delay}})
        results[shop.name] = Found()
        process.crawl(spider, shop=shop, found=results[shop.name], max_pages=settings.crawl["max_pages"])
    process.start()
    return results
