"""Run one scrape: discover buildings in the area, fetch each, and write a dated snapshot."""
from __future__ import annotations

import json
import logging
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import date

from . import BUILDINGS_FILE, SNAPSHOT_DIR
from .firecrawl import FirecrawlError, fetch_html
from .geo import SEARCH_BBOXES, assign_neighborhood
from .identity import UnitIndex
from .zillow import Building, Card, Unit, parse_building, parse_search, search_url

log = logging.getLogger("snapshot")
MAX_PAGES = 12
WORKERS = 2  # Firecrawl free-tier concurrency
RETRY_PASSES = 2  # extra passes over building pages that could not be fetched
RETRY_WAIT_S = 90  # pause before each extra pass, to let a rate limit clear


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s or "building"


def load_registry() -> dict[str, dict]:
    if BUILDINGS_FILE.exists():
        return {b["id"]: b for b in json.loads(BUILDINGS_FILE.read_text())}
    return {}


def save_registry(reg: dict[str, dict]) -> None:
    BUILDINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    rows = sorted(reg.values(), key=lambda b: (b["neighborhood"], b["name"]))
    BUILDINGS_FILE.write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n")


def discover(use_cache: bool) -> list[Card]:
    cards: dict[str, Card] = {}  # keyed by URL: the search boxes overlap at their edges
    for i, bbox in enumerate(SEARCH_BBOXES, 1):
        page, total = 1, 1
        while page <= total and page <= MAX_PAGES:
            html = fetch_html(search_url(bbox, page), use_cache=use_cache)
            page_cards, total = parse_search(html)
            log.info("search box %d page %d/%d: %d cards", i, page, total, len(page_cards))
            if not page_cards:
                raise ValueError(f"empty search box {i} page {page}/{total}")
            for c in page_cards:
                cards.setdefault(c.detail_url, c)
            page += 1
        if total > MAX_PAGES:
            raise ValueError(f"search box {i} has {total} pages, above limit {MAX_PAGES}")
    return list(cards.values())


def fetch_buildings(cards: list[Card], fetch, passes: int = RETRY_PASSES, wait_s: int = RETRY_WAIT_S,
                    sleep=time.sleep) -> tuple[dict[str, Building], list[Card]]:
    """Fetch every building page, going back over the ones that could not be fetched.

    `fetch(card)` returns a Building, None when the page could not be fetched (worth retrying), or
    False when it was fetched but is unusable (not retried). Returns ({detail_url: Building}, [cards
    still unfetched]).
    """
    got: dict[str, Building] = {}
    todo = list(cards)
    for attempt in range(passes + 1):
        if not todo:
            break
        if attempt:
            log.info("pass %d: retrying %d building pages after %ds", attempt + 1, len(todo), wait_s)
            sleep(wait_s)
        with ThreadPoolExecutor(WORKERS if attempt == 0 else 1) as pool:
            results = list(pool.map(fetch, todo))
        got.update({c.detail_url: b for c, b in zip(todo, results) if b})
        todo = [c for c, b in zip(todo, results) if b is None]
    return got, todo


def previous_building_ids(today: str) -> set[str]:
    """Buildings that had units in the most recent snapshot before `today`."""
    earlier = sorted(f for f in SNAPSHOT_DIR.glob("*.jsonl") if f.stem < today) if SNAPSHOT_DIR.exists() else []
    if not earlier:
        return set()
    return {json.loads(line)["building_id"] for line in earlier[-1].read_text().splitlines() if line.strip()}


def note_unlisted(entry: dict, today: str, b: Building, had_units: bool) -> None:
    """Record on the registry entry that a building stopped publishing units while still advertising.

    Its units were withheld from the feed, which says nothing about whether they were rented.
    """
    dates = set(entry.get("unlisted_dates", [])) - {today}
    if had_units and b.advertised and not b.units:
        dates.add(today)
    if dates:
        entry["unlisted_dates"] = sorted(dates)
    else:
        entry.pop("unlisted_dates", None)


def _row(today: str, bid: str, nb: str, u: Unit, url: str) -> dict:
    d = asdict(u)
    d.update(date=today, source="zillow", building_id=bid, neighborhood=nb, url=url)
    return d


def run(use_cache: bool = False, today: str | None = None, min_units: int = 50) -> int:
    today = today or date.today().isoformat()
    reg = load_registry()
    cards = discover(use_cache)

    building_cards: dict[str, Card] = {}
    singles: list[Card] = []
    for c in cards:
        if assign_neighborhood(c.lat, c.lng) is None:
            continue
        if c.building_id and "/apartments/" in c.detail_url:
            building_cards.setdefault(c.building_id, c)
        elif c.zpid and c.price:
            singles.append(c)
    # buildings seen in earlier runs but not in today's search still get checked (units may linger)
    for bid, b in reg.items():
        if b.get("source") == "zillow" and bid not in building_cards and not b.get("single"):
            building_cards[bid] = Card(None, b["url"], True, bid, b["name"], b["address"], b["lat"], b["lng"])
    log.info("%d buildings, %d single listings in area", len(building_cards), len(singles))

    def fetch(card: Card) -> Building | None | bool:
        try:
            html = fetch_html(card.detail_url, use_cache=use_cache)
        except FirecrawlError as e:
            log.warning("building %s not fetched: %s", card.detail_url, e)
            return None
        try:
            building = parse_building(html, card.detail_url)
            if building.building_id != card.building_id:
                raise ValueError(f"expected {card.building_id}, got {building.building_id}")
            return building
        except Exception as e:  # noqa: BLE001
            log.warning("building %s unusable: %s", card.detail_url, e)
            return False

    fetched, _ = fetch_buildings(list(building_cards.values()), fetch)
    # Both transport and parser failures must block false departures. Protect a
    # same-day snapshot too, in case a scheduled run is retried.
    listed_before = previous_building_ids(today)
    had_units = set(listed_before)
    existing = SNAPSHOT_DIR / f"{today}.jsonl"
    if existing.exists():
        had_units.update(json.loads(line)["building_id"] for line in existing.read_text().splitlines() if line.strip())
    holes = sorted(c.name or c.detail_url for c in building_cards.values()
                   if c.building_id in had_units and c.detail_url not in fetched)
    if holes:
        log.error("%d previously listed buildings unavailable; refusing to write snapshot: %s",
                  len(holes), ", ".join(holes[:10]))
        return 1

    rows: list[dict] = []
    for card in building_cards.values():
        b = fetched.get(card.detail_url)
        if b is None:
            continue
        lat, lng = b.lat or card.lat, b.lng or card.lng
        nb = assign_neighborhood(lat, lng)
        if nb is None:
            log.info("skip %s: outside area", b.name)
            continue
        entry = reg.setdefault(b.building_id, {"id": b.building_id, "first_seen": today})
        entry.update(
            name=b.name, slug=slugify(b.name), address=b.address, lat=lat, lng=lng, neighborhood=nb,
            url=b.url, source="zillow", unit_count=b.unit_count, last_seen=today,
        )
        if b.feed:  # an offline page names no feed; keep the last one seen
            entry["feed"] = b.feed
        note_unlisted(entry, today, b, b.building_id in listed_before)
        rows.extend(_row(today, b.building_id, nb, u, b.url) for u in b.units)
        log.info("%-40s %3d units", b.name[:40], len(b.units))

    for c in singles:
        nb = assign_neighborhood(c.lat, c.lng) or ""
        name = c.address.split(",")[0]
        entry = reg.setdefault(c.zpid, {"id": c.zpid, "first_seen": today})
        entry.update(name=name, slug=slugify(name), address=c.address, lat=c.lat, lng=c.lng, neighborhood=nb,
                     url=c.detail_url, source="zillow", single=True, unit_count=1, last_seen=today)
        u = Unit(unit_key=f"{c.zpid}:single", unit_number=None, beds=c.beds, baths=c.baths, sqft=c.sqft,
                 price=c.price, base_rent=None, fees_min=None)
        rows.append(_row(today, c.zpid, nb, u, c.detail_url))

    # ensure unique slugs
    seen: dict[str, str] = {}
    for b in reg.values():
        s = b["slug"]
        if s in seen and seen[s] != b["id"]:
            b["slug"] = f"{s}-{b['id'].lower()}"
        seen[b["slug"]] = b["id"]

    rows = list(UnitIndex().reconcile(today, rows).values())
    if len(rows) < min_units:
        log.error("only %d units scraped; refusing to write snapshot", len(rows))
        return 1
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    out = SNAPSHOT_DIR / f"{today}.jsonl"
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    save_registry(reg)
    log.info("wrote %s: %d units across %d buildings", out, len(rows), len({r['building_id'] for r in rows}))
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    sys.exit(run(use_cache="--cache" in sys.argv))
