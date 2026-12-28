"""Keeps every price that was read, in one SQLite file."""
import sqlite3
from pathlib import Path

from .checking import Checked

TABLES = """
CREATE TABLE IF NOT EXISTS checks (
    day TEXT, shop TEXT, status TEXT, note TEXT, pages INTEGER,
    PRIMARY KEY (day, shop));
CREATE TABLE IF NOT EXISTS prices (
    day TEXT, shop TEXT, key TEXT, code TEXT, name TEXT, cents INTEGER, currency TEXT,
    stock TEXT, held INTEGER, url TEXT, maybe TEXT,
    PRIMARY KEY (day, shop, key));
CREATE TABLE IF NOT EXISTS problems (
    day TEXT, shop TEXT, what TEXT, product TEXT, why TEXT, url TEXT);
"""


class History:
    def __init__(self, path, day: str = "9999-12-31"):
        """Questions are answered as they stood just before `day`."""
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(TABLES)
        self.day = day

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.db.close()

    def save(self, shop: str, currency: str, checked: Checked) -> bool:
        """Replaces what this day already has for the shop, so running twice adds nothing.

        A full check is never replaced by a broken one. Returns False in that case.
        """
        already = self.status(self.day, shop)
        if already and already["status"] == "ok" and checked.status != "ok":
            return False
        with self.db:
            for table in ("checks", "prices", "problems"):
                self.db.execute(f"DELETE FROM {table} WHERE day = ? AND shop = ?", (self.day, shop))
            self.db.execute("INSERT INTO checks VALUES (?,?,?,?,?)",
                            (self.day, shop, checked.status, checked.note, checked.pages))
            self.db.executemany("INSERT INTO prices VALUES (?,?,?,?,?,?,?,?,?,?,?)", [
                (self.day, shop, row.key, row.code, row.name, row.cents, currency, row.stock, row.held, row.url, row.maybe)
                for row in checked.rows])
            self.db.executemany("INSERT INTO problems VALUES (?,?,?,?,?,?)",
                                [(self.day, shop, *problem) for problem in checked.problems])
        return True

    def one(self, sql, *values):
        return self.db.execute(sql, values).fetchone()

    def all(self, sql, *values):
        return self.db.execute(sql, values).fetchall()

    def status(self, day, shop):
        return self.one("SELECT * FROM checks WHERE day = ? AND shop = ?", day, shop)

    def latest(self, shop, key):
        return self.one("SELECT * FROM prices WHERE shop = ? AND key = ? AND day < ? ORDER BY day DESC LIMIT 1",
                        shop, key, self.day)

    def last_trusted(self, shop, key):
        return self.one("SELECT * FROM prices WHERE shop = ? AND key = ? AND day < ? AND held = 0 AND cents > 0 "
                        "ORDER BY day DESC LIMIT 1", shop, key, self.day)

    def last_good_day(self, shop):
        return self.one("SELECT max(day) FROM checks WHERE shop = ? AND day < ? AND status = 'ok'",
                        shop, self.day)[0]

    def last_good_keys(self, shop) -> dict:
        rows = self.all("SELECT * FROM prices WHERE shop = ? AND day = ?", shop, self.last_good_day(shop))
        return {row["key"]: row for row in rows}

    def rows(self, day, shop):
        return self.all("SELECT * FROM prices WHERE day = ? AND shop = ? ORDER BY name", day, shop)

    def problems(self, day):
        return self.all("SELECT * FROM problems WHERE day = ? ORDER BY shop, what, product", day)

    def days(self):
        return [row["day"] for row in self.all("SELECT DISTINCT day FROM checks ORDER BY day")]
