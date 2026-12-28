"""Commands:

python -m price_tracker check              read the shops and make the report
python -m price_tracker report             make the report again from the saved prices
python -m price_tracker demo               a made-up week with three demo shops
"""
import argparse
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

from .checking import check_shop
from .history import History
from .report import write_report
from .settings import SettingsError, load


def check(settings, day: str) -> bool:
    from .spider import visit
    everything_read = True
    results = visit(settings)
    with History(settings.database, day) as history:
        for shop in settings.shops:
            checked = check_shop(shop, results[shop.name], settings, history)
            saved = history.save(shop.name, shop.currency, checked)
            read = sum(row.cents is not None for row in checked.rows)
            note = f" ({checked.note})" if checked.note else ""
            print(f"{day}  {shop.name}: {checked.status}, {read} prices from {checked.pages} pages{note}")
            if not saved:
                print("            Kept the full check from earlier today.")
            everything_read &= checked.status == "ok"
    return everything_read


def report(settings, day: str | None = None) -> None:
    with History(settings.database) as history:
        days = history.days()
        if not days:
            raise SettingsError("There are no saved prices yet. Run the check command first.")
        history.day = day or days[-1]
        numbers = write_report(settings, history)
    print(f"Report: {settings.report}")
    print("        " + ", ".join(f"{count} {name}" for name, count in numbers.items()))


def demo(config: Path) -> None:
    from demo_shop.server import DAYS, start
    settings = load(config)
    for file in (settings.database, settings.report):
        Path(file).unlink(missing_ok=True)
    for number, day in enumerate(DAYS, start=1):
        with start(number):
            # A new program each day, as it would be with a daily schedule.
            subprocess.run([sys.executable, "-m", "price_tracker", "check", "--config", str(config), "--day", day, "--no-report"],
                           env=os.environ | {"PRICE_TRACKER_DELAY": "0.05"}, check=False)
    report(settings)


def main() -> int:
    parser = argparse.ArgumentParser(prog="price_tracker", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["check", "report", "demo"])
    parser.add_argument("--config", default="config.toml", type=Path)
    parser.add_argument("--day", type=lambda text: date.fromisoformat(text).isoformat(), help="for example 2026-12-27")
    parser.add_argument("--no-report", action="store_true", help="only save the prices")
    options = parser.parse_args()
    try:
        if options.command == "demo":
            demo(options.config)
            return 0
        settings = load(options.config)
        if "PRICE_TRACKER_DELAY" in os.environ:    # shops on the internet still get at least 1 second
            settings.crawl["delay_seconds"] = float(os.environ["PRICE_TRACKER_DELAY"])
        day, complete = options.day, True
        if options.command == "check":
            day = day or date.today().isoformat()
            complete = check(settings, day)
        if not options.no_report:
            report(settings, day)
        return 0 if complete else 1      # 1 lets a scheduler notice that a shop wasn't fully read
    except SettingsError as error:
        print(error, file=sys.stderr)
        return 2
    except (PermissionError, OSError) as error:
        print(f"I couldn't write a file. If the report is open in Excel, close it and try again. ({error})", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
