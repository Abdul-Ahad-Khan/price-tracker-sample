import pytest

from price_tracker.cleaning import Unreadable, name_key, read_price, read_stock, tidy_name


@pytest.mark.parametrize("text, currency, mark, cents", [
    ("$1,299.00", "USD", ".", 129900),
    ("1.299,00 €", "EUR", ",", 129900),
    ("1 299,00\u00a0€", "EUR", ",", 129900),
    ("1'299.50", "USD", ".", 129950),
    ("£24.50 inc VAT", "GBP", ".", 2450),
    ("USD 45", "USD", ".", 4500),
    ("  $7.5 ", "USD", ".", 750),
    ("1.299 €", "EUR", ",", 129900),
])
def test_prices_in_different_styles(text, currency, mark, cents):
    assert read_price(text, currency, mark) == cents


@pytest.mark.parametrize("text, why", [
    ("", "No price"),
    (None, "No price"),
    ("Call for price", "No number"),
    ("$59.90 $52.90", "More than one"),
    ("$20 - $30", "More than one"),
    ("20% off", "percentage"),
    ("45,00 €", "EUR"),
    ("$0.00", "zero"),
    ("$1.299", "not written the way"),
    ("$45,00", "not written the way"),
    ("$1,29,900", "not written the way"),
])
def test_prices_that_could_be_wrong_are_refused(text, why):
    with pytest.raises(Unreadable, match=why):
        read_price(text, "USD", ".")


@pytest.mark.parametrize("text, stock", [
    ("In stock", "in"), ("Only 3 left", "in"), ("Auf Lager", "in"), ("https://schema.org/InStock", "in"),
    ("Sold out", "out"), ("Currently unavailable", "out"), ("Nicht auf Lager", "out"), ("https://schema.org/OutOfStock", "out"),
    ("Back soon", "unknown"), ("", "unknown"), (None, "unknown"),
])
def test_stock_wording(text, stock):
    assert read_stock(text) == stock


def test_names_are_tidied():
    assert tidy_name("  SALE! PELL   TRAVEL MUG ") == "Pell Travel Mug"
    assert tidy_name("New Orleans Mug") == "New Orleans Mug"


@pytest.mark.parametrize("one, two", [
    ("Tarnwick Gooseneck Kettle 1 L", "Tarnwick Kettle, Gooseneck (1000 ml)"),
    ("Pell Glass Server 600 ml", "PELL glass server 0,6 l"),
    ("Pell Paper Filters Size 2 100 Pack", "Pell Paper Filters Size 2, Pack of 100"),
])
def test_same_product_written_differently(one, two):
    assert name_key(one) == name_key(two)


@pytest.mark.parametrize("one, two", [
    ("Tarnwick Gooseneck Kettle 1 L", "Tarnwick Gooseneck Kettle 600 ml"),
    ("Pell Paper Filters Size 2", "Pell Paper Filters Size 4"),
    ("Olvera Hand Grinder", "Olvera Electric Burr Grinder"),
])
def test_different_products_stay_apart(one, two):
    assert name_key(one) != name_key(two)
