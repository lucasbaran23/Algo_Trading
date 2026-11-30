import os
import sys
from pathlib import Path

os.environ.setdefault("MARKETS", "all")       # the test suite covers every market; focus mode has its own test

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated_market_archive(tmp_path, monkeypatch):
    """Tests never read or write the purchased history in backend/data/market."""
    from app.data import intraday
    monkeypatch.setattr(intraday, "ARCHIVE_DIR", tmp_path / "market_archive")
    intraday._ARC.clear()
