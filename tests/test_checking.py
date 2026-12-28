"""The rules for matching, holding prices back and noticing changes, without opening any page."""
import pytest

from conftest import ROOT
from price_tracker.changes import find_changes
from price_tracker.checking import check_shop
from price_tracker.history import History
from price_tracker.settings import load
from price_tracker.spider import Found, polite_delay


class Week:
    """Feeds made-up listings to the checker, one day after another."""

    def __init__(self, path):
        self.settings, self.path = load(ROOT / "config.toml"), path
        self.shop = self.settings.shops[0]

    def day(self, number, *listings, failed=(), skipped=()):
        self.date = f"2026-12-{number:02}"
        found = Found([self.listing(*item) for item in listings], list(failed), list(skipped), 1)
        with History(self.path, self.date) as history:
            checked = check_shop(self.shop, found, self.settings, history)
            self.saved = history.save(self.shop.name, self.shop.currency, checked)
        return checked

    @staticmethod
    def listing(name, price, stock="In stock", barcode=""):
        return {"name": name, "price": price, "stock": stock, "barcode": barcode, "url": "http://127.0.0.1/x"}

    def changes(self):
        with History(self.path, self.date) as history:
            return [(change.what, change.code, change.before, change.after) for change in find_changes(history, [self.shop.name])]


@pytest.fixture
def week(tmp_path):
    return Week(tmp_path / "prices.db")


GRINDER, MUG = "Olvera Hand Grinder", "Pell Travel Mug 350 ml"


def test_barcode_wins_over_the_name(week):
    row = week.day(1, ("Some other name", "$10", "In stock", "2000000000039")).rows[0]
    assert row.code == "BB-03"


def test_same_name_with_another_barcode_goes_to_a_person(week):
    checked = week.day(1, (GRINDER, "$10", "In stock", "2999999999999"))
    assert checked.rows[0].code is None
    assert "another barcode" in checked.problems[0][2]


def test_a_similar_name_is_suggested_but_never_matched(week):
    checked = week.day(1, ("Olvera Hand Grinder Pro", "$10"))
    assert checked.rows[0].code is None
    assert checked.problems[0][2] == "Might be BB-03, Olvera Hand Grinder"


def test_a_decision_in_the_matches_file_is_used(week):
    week.settings.matches[week.shop.name, "handmühle x"] = "BB-03"
    week.settings.matches[week.shop.name, "olvera hand grinder pro"] = "none"
    checked = week.day(1, ("Handmühle X", "$10"), ("Olvera Hand Grinder Pro", "$12"))
    assert [row.code for row in checked.rows] == ["BB-03", None]
    assert checked.problems == []


def test_listed_twice_keeps_the_cheapest_in_stock(week):
    checked = week.day(1, (GRINDER, "$70", "Sold out"), (GRINDER, "$76"), (GRINDER, "$74"))
    assert [(row.cents, row.stock) for row in checked.rows] == [(7400, "in")]
    assert checked.problems[0][0] == "Listed twice"


def test_exact_repeats_are_dropped_quietly(week):
    checked = week.day(1, (GRINDER, "$70"), (GRINDER, "$70"))
    assert len(checked.rows) == 1 and checked.problems == []


def test_a_wild_price_waits_for_a_second_check(week):
    week.day(1, (MUG, "$23.00"))
    assert week.day(2, (MUG, "$2.30")).rows[0].held
    assert week.changes() == []
    assert not week.day(3, (MUG, "$2.30")).rows[0].held
    assert week.changes() == [("Price down", "BB-12", 2300, 230)]


def test_a_wild_price_that_goes_away_leaves_no_change(week):
    week.day(1, (MUG, "$23.00"))
    week.day(2, (MUG, "$2.30"))
    assert not week.day(3, (MUG, "$23.00")).rows[0].held
    assert week.changes() == []


def test_price_and_stock_changes(week):
    week.day(1, (GRINDER, "$70"), (MUG, "$20", "Sold out"))
    week.day(2, (GRINDER, "$70", "Sold out"), (MUG, "$22"), ("Pell Enamel Cup", "$9"))
    assert week.changes() == [("Out of stock", "BB-03", 7000, 7000), ("Back in stock", "BB-12", 2000, 2200),
                              ("Price up", "BB-12", 2000, 2200), ("New at this shop", None, None, 900)]


def test_no_longer_listed_only_when_the_shop_was_fully_read(week):
    week.day(1, (GRINDER, "$70"), (MUG, "$20"), ("Pell Enamel Cup", "$9"))
    assert week.day(2, (GRINDER, "$70"), failed=[("http://127.0.0.1/y", "The page answered with error 500")]).status == "partial"
    assert week.changes() == []
    week.day(3, (GRINDER, "$70"), ("Pell Enamel Cup", "$9"))
    assert week.changes() == [("No longer listed", "BB-12", 2000, None)]


def test_an_unreadable_price_is_not_the_same_as_gone(week):
    week.day(1, (GRINDER, "$70"), (MUG, "$20"))
    checked = week.day(2, (GRINDER, "$70"), (MUG, "Call for price"))
    assert checked.problems[0][0] == "Price not read" and "Call for price" in checked.problems[0][2]
    assert week.changes() == []
    week.day(3, (GRINDER, "$70"), (MUG, "$19"))
    assert week.changes() == [("Price down", "BB-12", 2000, 1900)]


def test_far_fewer_products_than_usual_is_only_partly_read(week):
    week.day(1, *[(f"Cup number {number}", "$5") for number in range(10)])
    checked = week.day(2, ("Cup number 1", "$5"))
    assert (checked.status, checked.note) == ("partial", "Products read: 1, last time: 10")
    assert week.changes() == []


def test_a_full_check_is_not_replaced_by_a_broken_one(week):
    week.day(1, (GRINDER, "$70"))
    week.day(1, failed=[("http://127.0.0.1/", "The page did not open")])
    assert not week.saved
    with History(week.path) as history:
        assert history.rows("2026-12-01", week.shop.name)[0]["cents"] == 7000


def test_no_products_at_all_means_the_layout_changed(week):
    checked = week.day(1)
    assert checked.status == "failed" and "layout has probably changed" in checked.note


def test_shops_on_the_internet_always_get_a_second_between_pages(week):
    assert polite_delay(week.shop, 0) == 0
    week.shop.start_url = "https://shop.example/"
    assert polite_delay(week.shop, 0) == 1
    assert polite_delay(week.shop, 5) == 5
