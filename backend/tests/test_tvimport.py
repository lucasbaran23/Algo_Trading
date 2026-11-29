"""TradingView export import: file-name parsing, time formats, source priority, folder scan and coverage."""
from pathlib import Path

import pandas as pd
import pytest

from app.data import intraday, tvimport


class _S:
    def __init__(self, d):
        self.cache_dir = d


class _MD:
    def __init__(self, d):
        self.settings = _S(d)


def _csv(path: Path, start="2026-11-20 09:30", n=5, iso=False, extra=True):
    t = pd.date_range(start, periods=n, freq="1min", tz="America/New_York")
    df = pd.DataFrame({"time": t.strftime("%Y-%m-%dT%H:%M:%S%z") if iso else ((t.tz_convert("UTC") - pd.Timestamp("1970-01-01", tz="UTC")) // pd.Timedelta(seconds=1)),
                       "open": [100.0 + i for i in range(n)], "high": [101.0 + i for i in range(n)], "low": [99.0 + i for i in range(n)],
                       "close": [100.5 + i for i in range(n)], "Volume": [10 * (i + 1) for i in range(n)]})
    if extra:
        df["RSI"] = 50.0
        df["Basis"] = 100.0
    df.to_csv(path, index=False)
    return path


def test_parse_names():
    assert tvimport.parse_name("CME_MINI_ES1!, 1.csv") == ("ES", 1)
    assert tvimport.parse_name("NYMEX_CL1!, 5_3fa2b.csv") == ("CL", 5)
    assert tvimport.parse_name("COMEX_MGC1!, 15.csv") == ("GC", 15)
    assert tvimport.parse_name("CBOT_MINI_YM1!, 1D.csv") == ("YM", 1440)
    assert tvimport.parse_name("NYMEX_NGZ2026, 60.csv") == ("NG", 60)
    assert tvimport.parse_name("random.csv") == (None, None)


def test_unix_and_iso_times_give_close_stamps(tmp_path):
    a = tvimport.read_csv(_csv(tmp_path / "a.csv"), 1)
    b = tvimport.read_csv(_csv(tmp_path / "b.csv", iso=True), 1)
    assert list(a.columns) == ["open", "high", "low", "close", "volume", "res", "src"]       # indicators dropped
    assert a.index[0] == pd.Timestamp("2026-11-20 09:31") and a.index.equals(b.index)       # 09:30 bar closes at 09:31
    assert (a["src"] == "TV").all() and a["volume"].iloc[-1] == 50


def test_source_priority():
    idx = pd.DatetimeIndex(["2026-11-20 09:31", "2026-11-20 09:32"], name="ts")
    yh = pd.DataFrame({"open": 1.0, "high": 1, "low": 1, "close": 1.0, "volume": 1, "res": 1, "src": "YH"}, index=idx)
    tv = yh.assign(close=2.0, src="TV")
    db = yh.iloc[:1].assign(close=3.0, src="DB")
    m = intraday.merge_bars(intraday.merge_bars(db, tv), yh)          # Yahoo arriving last must not overwrite
    assert list(m["close"]) == [3.0, 2.0] and list(m["src"]) == ["DB", "TV"]


def test_scan_imports_moves_and_reports(tmp_path):
    md = _MD(tmp_path / "cache")
    inbox = tmp_path / "Downloads"
    inbox.mkdir()
    _csv(inbox / "CME_MINI_ES1!, 1.csv")
    _csv(inbox / "CME_MINI_ES1!, 5.csv", n=3)
    (inbox / "notes.csv").write_text("a,b\n1,2\n")
    res = tvimport.scan(md, inbox)
    assert {r["tf_min"] for r in res} == {1, 5} and all("error" not in r for r in res)
    assert (inbox / "imported" / "CME_MINI_ES1!, 1.csv").exists() and (inbox / "notes.csv").exists()
    store = intraday._store_path(md, "ES")
    assert store.exists() and len(pd.read_csv(store)) == 5                # only 1-minute bars go into the store
    cov = tvimport.coverage(md)["ES"]
    assert cov["store"]["bars_by_source"] == {"TV": 5} and set(cov["archive"]) == {"1m", "5m"}
    # importing the same file again adds nothing
    _csv(inbox / "CME_MINI_ES1!, 1.csv")
    again = tvimport.scan(md, inbox)
    assert again[0]["new_bars_in_store"] == 0


def test_bad_file_is_reported(tmp_path):
    p = tmp_path / "CME_MINI_ES1!, 1.csv"
    p.write_text("foo,bar\n1,2\n")
    with pytest.raises(ValueError):
        tvimport.import_file(_MD(tmp_path), p)
