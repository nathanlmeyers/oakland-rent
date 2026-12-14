"""Downtown Oakland rent tracker: scrape, diff, and build a static dashboard."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
SNAPSHOT_DIR = DATA_DIR / "snapshots"
ARCHIVE_DIR = DATA_DIR / "archive"  # sparse third-party price points, e.g. Wayback Machine captures
BUILDINGS_FILE = DATA_DIR / "buildings.json"
SITE_DATA = ROOT / "site" / "data" / "db.json"
