"""Runs the real program against the demo shops, then opens the Excel file it made."""
import shutil
import sqlite3
import subprocess

import openpyxl
import pytest


def sheet(project, name, **options):
    book = openpyxl.load_workbook(project.folder / "output" / "price-report.xlsx", **options)
    return [list(row) for row in book[name].iter_rows(min_row=5, values_only=True)]


def saved(project, sql):
    with sqlite3.connect(project.folder / "output" / "prices.db") as database:
        return database.execute(sql).fetchall()


def test_three_layouts_give_one_clean_table(project):
    done = project("2026-12-21")
    assert done.returncode == 0, done.stdout + done.stderr
    kettle, *_ = sheet(project, "Compare", data_only=True)
    # 62.00 dollars, 56.00 euros at 1.10 and 47.50 pounds at 1.30
    assert kettle == ["BB-01", "Tarnwick Gooseneck Kettle 1 L", 64, 62, 61.6, 61.75, 61.6, "Europa Demo", 2.4,
                      pytest.approx(2.4 / 61.6), "Cheaper elsewhere"]
    assert saved(project, "SELECT count(*) FROM prices WHERE shop = 'Northside Demo'") == [(12,)]   # 13 cards, one repeat


def test_an_undecided_match_does_not_say_not_sold(project):
    project("2026-12-21")
    dripper = sheet(project, "Compare", data_only=True)[4]
    assert (dripper[0], dripper[4]) == ("BB-05", "Unclear match")


def test_robots_txt_is_respected(project):
    project("2026-12-21")
    assert "/robots.txt" in project.visited
    assert "/mill-lane/trade/prices" not in project.visited


def test_checking_twice_on_one_day_adds_nothing(project):
    project("2026-12-21")
    before = saved(project, "SELECT count(*) FROM prices"), saved(project, "SELECT count(*) FROM problems")
    project("2026-12-21")
    assert (saved(project, "SELECT count(*) FROM prices"), saved(project, "SELECT count(*) FROM problems")) == before


def test_a_shop_that_is_down_does_not_stop_the_others(project):
    project("2026-12-21")
    done = project("2026-12-22", broken=("/mill-lane/",))
    assert done.returncode == 1
    assert "Mill Lane Demo: failed, 0 prices from 0 pages (The page answered with error 503)" in done.stdout
    assert project.visited.count("/mill-lane/") == 3      # one try and two more
    assert [row[5] for row in sheet(project, "Compare", data_only=True)][:2] == ["Not read", "Not sold"]
    assert "No longer listed" not in [row[0] for row in sheet(project, "Changes", data_only=True)]


def test_one_broken_page_is_reported_and_the_rest_is_used(project):
    project("2026-12-21")
    done = project("2026-12-22", broken=("/mill-lane/p/2000000000091",))
    assert "Mill Lane Demo: partial, 6 prices from 7 pages" in done.stdout
    server = sheet(project, "Compare", data_only=True)[8]
    assert (server[0], server[5]) == ("BB-09", "Not read")


def test_a_changed_layout_is_noticed(project):
    project("2026-12-21")
    done = project("2026-12-22", new_layout=True)
    assert "Northside Demo: failed" in done.stdout and "layout has probably changed" in done.stdout


def test_a_page_limit_stops_the_visit(project):
    config = project.folder / "config.toml"
    config.write_text(config.read_text(encoding="utf-8").replace("max_pages = 200", "max_pages = 3"), encoding="utf-8")
    done = project("2026-12-21")
    assert "Mill Lane Demo: partial, 2 prices from 3 pages" in done.stdout


def test_names_from_a_shop_never_run_as_formulas(project, monkeypatch):
    from demo_shop import server
    monkeypatch.setattr(server, "NORTHSIDE", [('=HYPERLINK("http://example.com","Click")', "", "$5.00", {})])
    project("2026-12-21")
    names = [row[2] for row in sheet(project, "Prices")]
    book = openpyxl.load_workbook(project.folder / "output" / "price-report.xlsx")
    cell = book["Prices"].cell(5 + names.index('=HYPERLINK("http://example.com","Click")'), 3)
    assert cell.data_type == "s"


@pytest.mark.parametrize("file, old, new, message", [
    ("my_prices.csv", "64.00", "sixty", "'sixty' is not a price"),
    ("my_prices.csv", "BB-02", "BB-01", "BB-01 is there twice"),
    ("config.toml", "GBP = 1.30", "", "there is no rate for GBP"),
    ("config.toml", 'home_currency = "USD"', "", "missing the line 'home_currency'"),
    ("matches.csv", "BB-11", "BB-99", "BB-99, which is not in your price list"),
])
def test_mistakes_in_the_settings_are_named(project, file, old, new, message):
    path = project.folder / file
    path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
    done = project("2026-12-21")
    assert done.returncode == 2 and message in done.stderr


OFFICE = shutil.which("soffice")


@pytest.mark.skipif(not OFFICE, reason="needs LibreOffice")
def test_a_spreadsheet_program_gets_the_same_results(project):
    """The results stored beside the formulas are what LibreOffice works out by itself."""
    project("2026-12-21", 6, "--no-report")
    project("2026-12-22", 7)
    ours = project.folder / "output" / "price-report.xlsx"
    # Remove the stored results first, so nothing but a real calculation can put them back.
    book = openpyxl.load_workbook(ours)
    formulas = [(tab.title, cell.coordinate) for tab in book for row in tab.iter_rows() for cell in row if cell.data_type == "f"]
    book.save(project.folder / "empty.xlsx")
    subprocess.run([OFFICE, "--headless", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", str(project.folder / "new"),
                    str(project.folder / "empty.xlsx")], check=True, capture_output=True, timeout=120)
    stored = openpyxl.load_workbook(ours, data_only=True)
    worked_out = openpyxl.load_workbook(project.folder / "new" / "empty.xlsx", data_only=True)
    assert len(formulas) > 150
    for tab, place in formulas:
        mine, theirs = stored[tab][place].value, worked_out[tab][place].value
        if isinstance(mine, (int, float)):
            assert theirs == pytest.approx(mine), (tab, place)
        else:
            assert (theirs or "") == (mine or ""), (tab, place)
