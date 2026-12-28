"""Compares a day with the check before it."""
from dataclasses import dataclass

from .history import History


@dataclass
class Change:
    shop: str
    code: str | None
    name: str
    what: str
    currency: str
    before: int | None
    after: int | None

    @property
    def percent(self) -> float | None:
        if self.before and self.after and self.before != self.after:
            return (self.after - self.before) / self.before
        return None


def find_changes(history: History, shops: list[str]) -> list[Change]:
    """Changes on history.day. A shop that wasn't fully read never has 'no longer listed'."""
    changes = []
    for shop in shops:
        status = history.status(history.day, shop)
        earlier = history.last_good_keys(shop)
        if status is None or status["status"] == "failed" or not earlier:
            continue
        today = history.rows(history.day, shop)

        def add(row, what, before, after):
            changes.append(Change(shop, row["code"], row["name"], what, row["currency"], before, after))

        for row in today:
            if row["held"] or row["cents"] is None:
                continue
            old = history.last_trusted(shop, row["key"])
            if old is None:
                if history.latest(shop, row["key"]) is None:
                    add(row, "New at this shop", None, row["cents"])
                continue
            if row["cents"] != old["cents"]:
                add(row, "Price down" if row["cents"] < old["cents"] else "Price up", old["cents"], row["cents"])
            if (old["stock"], row["stock"]) == ("in", "out"):
                add(row, "Out of stock", old["cents"], row["cents"])
            if (old["stock"], row["stock"]) == ("out", "in"):
                add(row, "Back in stock", old["cents"], row["cents"])
        if status["status"] == "ok":
            seen = {row["key"] for row in today}
            for key, row in earlier.items():
                if key not in seen:
                    add(row, "No longer listed", row["cents"], None)
    order = ["Price down", "Out of stock", "Back in stock", "Price up", "New at this shop", "No longer listed"]
    return sorted(changes, key=lambda change: (order.index(change.what), change.percent or 0, change.name))
