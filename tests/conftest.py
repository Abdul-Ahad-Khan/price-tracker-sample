import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from demo_shop.server import start  # noqa: E402


@pytest.fixture
def project(tmp_path):
    """A copy of the settings in an empty folder, with a way to run one check against the demo shops."""
    for name in ("config.toml", "my_prices.csv", "matches.csv"):
        shutil.copy(ROOT / name, tmp_path / name)
    with socket.socket() as free:       # any free port, so two test runs can't get in each other's way
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    config = tmp_path / "config.toml"
    config.write_text(config.read_text(encoding="utf-8").replace("8765", str(port)), encoding="utf-8")

    def check(day, number=1, *extra, **server_options):
        with start(number, port, **server_options) as server:
            done = subprocess.run(
                [sys.executable, "-m", "price_tracker", "check", "--config", str(tmp_path / "config.toml"), "--day", day, *extra],
                cwd=ROOT, env=os.environ | {"PRICE_TRACKER_DELAY": "0", "PYTHONIOENCODING": "utf-8"},
                capture_output=True, text=True, encoding="utf-8", timeout=120)
        check.visited = [path for _, path in server.visited]
        return done

    check.folder = tmp_path
    return check
