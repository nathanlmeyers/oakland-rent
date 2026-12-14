"""CLI: python -m scraper scrape|build|all [--cache] [--date YYYY-MM-DD]"""
from __future__ import annotations

import argparse
import logging
import sys


def main() -> int:
    ap = argparse.ArgumentParser(prog="scraper")
    ap.add_argument("cmd", choices=["scrape", "build", "all"])
    ap.add_argument("--cache", action="store_true", help="reuse locally cached Firecrawl responses")
    ap.add_argument("--date", help="snapshot date override (YYYY-MM-DD)")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if a.cmd in ("scrape", "all"):
        from .snapshot import run
        rc = run(use_cache=a.cache, today=a.date)
        if rc:
            return rc
    if a.cmd in ("build", "all"):
        from .build import build
        build()
    return 0


if __name__ == "__main__":
    sys.exit(main())
