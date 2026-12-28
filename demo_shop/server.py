"""Three small made-up shops on this computer, each built in a different way.

Run `python -m demo_shop.server` and open http://127.0.0.1:8765/ to look at them.
"""
import json
import sys
import threading
import time
from contextlib import contextmanager
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .products import EUROPA, MILL_LANE, NORTHSIDE, on_day

PORT = 8765
DAYS = [f"2026-12-{number}" for number in range(21, 28)]
PER_PAGE = 6
STYLE = """body{font:16px Arial;max-width:900px;margin:30px auto;color:#222}.card{display:inline-block;width:250px;
border:1px solid #ddd;padding:14px;margin:6px;vertical-align:top}.was{color:#888;text-decoration:line-through}
td{padding:8px 20px;border-bottom:1px solid #ddd}"""


def page(title, body):
    return (f'<!doctype html><html lang="en"><meta charset="utf-8"><title>{title}</title><style>{STYLE}</style>'
            f"<h1>{title}</h1><p>A made-up shop for testing. Nothing here is for sale.</p>{body}</html>")


def northside(day, number, new_layout):
    products = list(on_day(NORTHSIDE, day))
    shown = products[(number - 1) * PER_PAGE:number * PER_PAGE]
    card = "tile-v2" if new_layout else "card"
    body = "".join(
        f'<article class="{card}" data-ean="{item["barcode"]}"><h2><a href="/northside/item/{item["barcode"]}">{escape(item["name"])}</a></h2>'
        f'<p class="price"><span class="was">{item["was"]}</span> <span class="now">{item["price"]}</span></p>'
        f'<p class="stock">{"In stock" if item["stock"] == "in" else "Sold out"}</p></article>' for item in shown)
    if number * PER_PAGE < len(products):
        body += f'<p><a class="next" href="/northside/?page={number + 1}">Next page</a></p>'
    return page("Northside Demo", body)


def europa(day):
    rows = "".join(f'<tr class="artikel"><td>{escape(item["name"])}</td><td>{item["price"].replace(" ", "&nbsp;")}</td>'
                   f'<td>{"Auf Lager" if item["stock"] == "in" else "Ausverkauft"}</td></tr>' for item in on_day(EUROPA, day))
    return page("Europa Demo", f'<table id="preise"><tr><th>Artikel<th>Preis<th>Lager</tr>{rows}</table>')


def mill_lane(day):
    links = "".join(f'<li><a href="/mill-lane/p/{item["barcode"]}">{escape(item["name"])}</a></li>' for item in on_day(MILL_LANE, day))
    return page("Mill Lane Demo", f'<ul class="range">{links}<li><a href="/mill-lane/trade/prices">Trade prices</a></li></ul>')


def mill_lane_product(day, barcode):
    item = next((item for item in on_day(MILL_LANE, day) if item["barcode"] == barcode), None)
    if item is None:
        return None
    data = {"@context": "https://schema.org", "@type": "Product", "name": item["name"], "gtin13": barcode,
            "offers": {"@type": "Offer", "price": item["price"], "priceCurrency": "GBP",
                       "availability": "https://schema.org/InStock" if item["stock"] == "in" else "https://schema.org/OutOfStock"}}
    return page(escape(item["name"]), f'<script type="application/ld+json">{json.dumps(data)}</script><p>£{item["price"]} inc VAT</p>')


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        server, path = self.server, self.path
        server.visited.append((time.monotonic(), path))
        body, kind, code = None, "text/html; charset=utf-8", 200
        if path == "/robots.txt":
            body, kind = "User-agent: *\nDisallow: /mill-lane/trade/\n", "text/plain"
        elif any(path.startswith(broken) for broken in server.broken):
            code, body = 503, page("Down for maintenance", "")
        elif path == "/":
            body = page("Demo shops", '<p><a href="/northside/">Northside</a> · <a href="/europa/preisliste">Europa</a> · '
                                      '<a href="/mill-lane/">Mill Lane</a></p>')
        elif path == "/northside/" or path.startswith("/northside/?page="):
            body = northside(server.day, int(path.partition("=")[2] or 1), server.new_layout)
        elif path == "/europa/preisliste":
            body = europa(server.day)
        elif path == "/mill-lane/":
            body = mill_lane(server.day)
        elif path.startswith("/mill-lane/p/"):
            body = mill_lane_product(server.day, path.rsplit("/", 1)[1])
        if body is None:
            code, body = 404, page("Page not found", "")
        content = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, *_):
        pass


# What goes wrong in the demo week, on purpose: day 5 the shop is down, day 7 one page is.
BROKEN = {5: ("/mill-lane/",), 7: ("/mill-lane/p/2000000000091",)}


@contextmanager
def start(day=1, port=PORT, broken=None, new_layout=False):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.day, server.new_layout, server.visited = day, new_layout, []
    server.broken = BROKEN.get(day, ()) if broken is None else broken
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    today = int(sys.argv[1]) if len(sys.argv) > 1 else 7
    with start(today):
        print(f"The demo shops, day {today}: http://127.0.0.1:{PORT}/  (Ctrl+C to stop)")
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
