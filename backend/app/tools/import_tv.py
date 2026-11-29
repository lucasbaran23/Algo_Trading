"""Import TradingView chart-data exports into the market database (see app/data/tvimport.py and docs/DATA_PIPELINE.md).

    python -m app.tools.import_tv FILE [FILE ...] [--symbol ES] [--tf 1] [--tz America/Chicago]
    python -m app.tools.import_tv --scan [FOLDER]        # default folder: TV_IMPORT_DIR
    python -m app.tools.import_tv --coverage             # what the database holds
"""
from __future__ import annotations

import argparse
import json

from ..config import Settings
from ..data import tvimport


class _MD:
    def __init__(self, settings):
        self.settings = settings


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="*")
    ap.add_argument("--symbol")
    ap.add_argument("--tf", type=int, help="timeframe in minutes (1, 5, 15, 60, 1440)")
    ap.add_argument("--tz", help="time zone of naive ISO times in the file")
    ap.add_argument("--scan", nargs="?", const="", default=None, metavar="FOLDER")
    ap.add_argument("--keep", action="store_true", help="with --scan: do not move imported files")
    ap.add_argument("--coverage", action="store_true")
    a = ap.parse_args()
    md = _MD(Settings())
    if a.scan is not None:
        print(json.dumps(tvimport.scan(md, a.scan or None, move=not a.keep), indent=1))
    for f in a.files:
        try:
            print(json.dumps(tvimport.import_file(md, f, a.symbol, a.tf, a.tz)))
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({"file": f, "error": str(exc)}))
    if a.coverage or not (a.files or a.scan is not None):
        print(json.dumps(tvimport.coverage(md), indent=1))


if __name__ == "__main__":
    main()
