"""Turn all snapshots into site/data/db.json for the static dashboard."""
from __future__ import annotations

import json
import logging
import statistics
from collections import Counter, defaultdict
from datetime import date, timedelta

from . import ARCHIVE_DIR, BUILDINGS_FILE, SITE_DATA, SNAPSHOT_DIR
from .events import diff_events, load_snapshots
from .geo import CORE_NEIGHBORHOODS, NEIGHBORHOOD_ORDER, NEIGHBORHOODS
from .identity import UnitIndex

log = logging.getLogger("build")
SIZES = ["all", "0", "1", "2", "3"]  # 3 = 3+ beds
EST_MIN_BUILDINGS = 10  # fewer matched buildings than this and an archived date gets no estimated median


def size_of(beds) -> str:
    if beds is None:
        return "all"
    return "3" if beds >= 3 else str(int(beds))


def median(vals: list[int]) -> int | None:
    return int(round(statistics.median(vals))) if vals else None


def medians_by_size(rows) -> dict[str, int | None]:
    by: dict[str, list[int]] = defaultdict(list)
    for r in rows:
        by["all"].append(r["price"])
        if r.get("beds") is not None:
            by[size_of(r["beds"])].append(r["price"])
    return {s: median(by.get(s, [])) for s in SIZES}


def load_archive(archive_dir) -> list[dict]:
    """Archived price points (lowest asking rent per building and size), oldest first."""
    if not archive_dir.exists():
        return []
    return sorted((json.loads(f.read_text()) for f in archive_dir.glob("*.json")), key=lambda a: a["date"])


def floors(snapshots, archive) -> dict[str, list]:
    """Per building: [date, {size: lowest asking rent}, source] for every date we have, oldest first.

    Snapshot rows have source "". Archived rows carry their source name and the archived page's
    URL as a fourth element; a Zillow search card's "from" price equals the lowest unit price on
    the building page, so the two are comparable.
    """
    out: dict[str, list] = defaultdict(list)
    for d, rows in snapshots:
        mins: dict[str, dict[str, int]] = defaultdict(dict)
        for r in rows.values():
            if r.get("beds") is None:
                continue
            k, m = size_of(r["beds"]), mins[r["building_id"]]
            m[k] = min(m.get(k, r["price"]), r["price"])
        for bid, m in mins.items():
            out[bid].append([d, m, ""])
    for a in archive:
        for b in a["buildings"]:
            out[b["id"]].append([a["date"], b["from"], a["source"], b.get("url") or a["url"]])
    for rows in out.values():
        rows.sort(key=lambda r: r[0])
    return out


def estimates(archive, floor, series, members=None) -> dict[str, dict[str, list]]:
    """Estimated medians for archived dates: {date: {size: [estimate, low, high, buildings]}}.

    An archive only has each building's lowest asking rent, so it cannot give a median directly.
    Instead the nearest snapshot's median is scaled by how far those same buildings' lowest rents
    moved (the median ratio), once from the snapshot before and once from the snapshot after.
    The estimate is the mean of the two; low and high are the two individual results.
    `members` limits the buildings used (None = all of them). An archive file can opt out with
    "median_estimate": false when its prices are too partial to carry the median.
    """
    snap_floor = {bid: {r[0]: r[1] for r in rows if not r[2]} for bid, rows in floor.items()}
    dates = sorted(series)
    out: dict[str, dict[str, list]] = {}
    for a in archive:
        if a["date"] in series or a.get("median_estimate") is False:
            continue
        anchors = [max((d for d in dates if d < a["date"]), default=None), min((d for d in dates if d > a["date"]), default=None)]
        point = {}
        for size in SIZES:
            guesses, n = [], 0
            for anchor in anchors:
                base = series[anchor].get(size) if anchor else None
                ratios, seen = [], set()
                for b in a["buildings"]:
                    if members is not None and b["id"] not in members:
                        continue
                    then = snap_floor.get(b["id"], {}).get(anchor, {})
                    for k, price in b["from"].items():
                        if (size == "all" or k == size) and then.get(k):
                            ratios.append(price / then[k])
                            seen.add(b["id"])
                if base and len(seen) >= EST_MIN_BUILDINGS:
                    guesses.append(base * statistics.median(ratios))
                    n = max(n, len(seen))
            if guesses:
                point[size] = [round(sum(guesses) / len(guesses)), round(min(guesses)), round(max(guesses)), n]
        if point:
            out[a["date"]] = point
    return out


def build() -> dict:
    index = UnitIndex()
    snapshots = load_snapshots(SNAPSHOT_DIR, index=index)
    if not snapshots:
        raise SystemExit("no snapshots to build from")
    registry = {b["id"]: b for b in json.loads(BUILDINGS_FILE.read_text())}
    archive = load_archive(ARCHIVE_DIR)
    floor = floors(snapshots, archive)
    dates = [d for d, _ in snapshots]
    last_date, last_rows = snapshots[-1]
    cutoff30 = (date.fromisoformat(last_date) - timedelta(days=30)).isoformat()
    week_ago = (date.fromisoformat(last_date) - timedelta(days=7)).isoformat()
    prev_week_rows = next((rows for d, rows in snapshots if d == week_ago), None)

    # --- unit histories ---
    units: dict[str, dict] = {}
    for d, rows in snapshots:
        for k, r in rows.items():
            u = units.get(k)
            if u is None:
                u = units[k] = {"b": r["building_id"], "n": r.get("unit_number"), "beds": r.get("beds"),
                                "baths": r.get("baths"), "sqft": r.get("sqft"), "h": [], "first": d, "url": r.get("url")}
            if u["h"] and u["h"][-1][1] != r["price"]:
                u["last_change"] = {"date": d, "from": u["h"][-1][1]}
            u["h"].append([d, r["price"]])
            u["last"] = d
            u["beds"], u["baths"], u["sqft"] = r.get("beds", u["beds"]), r.get("baths", u["baths"]), r.get("sqft", u["sqft"])
            u["offers"] = r.get("special_offers") or []
            u["avail"] = r.get("available_from")
            u["base"] = r.get("base_rent")
    for k, u in units.items():
        prices = [p for _, p in u["h"]]
        u["orig"], u["low"], u["high"] = prices[0], min(prices), max(prices)
        u["active"] = k in last_rows
        u["now"] = last_rows[k]["price"] if u["active"] else None

    # --- events (enriched) ---
    # Initial observations belong in the price histories, outside the change feed.
    unlisted_dates = {bid: b["unlisted_dates"] for bid, b in registry.items() if b.get("unlisted_dates")}
    events = [e for e in diff_events(snapshots, unlisted_dates) if not e.get("baseline")]
    # How each unit no longer listed left the feed the last time it did.
    gone = {e["unit_key"]: e["kind"] for e in events if e["kind"] in ("rented", "unlisted")}
    for e in events:
        u = units[e["unit_key"]]
        b = registry.get(e["building_id"], {})
        e.update(building=b.get("name"), slug=b.get("slug"), nb=b.get("neighborhood"), n=u["n"],
                 beds=u["beds"], sqft=u["sqft"], delta=(e["price"] - e["from"]) if "from" in e else 0)
    kind_rank = {"cut": 0, "increase": 1, "new": 2, "relisted": 3, "rented": 4, "unlisted": 5}
    events.sort(key=lambda e: (e["date"], -kind_rank[e["kind"]], abs(e.get("delta", 0)), e["unit_key"]), reverse=True)

    # --- series ---
    # Headline series: core neighborhoods only, so the trend is not shifted by areas added later.
    series = {d: medians_by_size([r for r in rows.values() if r.get("neighborhood") in CORE_NEIGHBORHOODS])
              for d, rows in snapshots}
    # "Everything" series: every tracked unit. It shifts when a neighborhood is added.
    series_all = {d: medians_by_size(rows.values()) for d, rows in snapshots}
    series_nb: dict[str, dict[str, dict]] = {}
    for d, rows in snapshots:
        by_nb: dict[str, list] = defaultdict(list)
        for r in rows.values():
            by_nb[r.get("neighborhood") or "Other"].append(r)
        for nb, rs in by_nb.items():
            series_nb.setdefault(nb, {})[d] = medians_by_size(rs)
    counts_series = {d: len(rows) for d, rows in snapshots}
    # Estimated medians for archived dates, kept apart from the measured series above.
    in_nb: dict[str, set] = defaultdict(set)
    for bid, b in registry.items():
        in_nb[b.get("neighborhood") or "Other"].add(bid)
    core_ids = set().union(*(in_nb[n] for n in CORE_NEIGHBORHOODS))
    series_est = {"core": estimates(archive, floor, series, core_ids), "all": estimates(archive, floor, series_all),
                  "nb": {nb: e for nb, s in series_nb.items() if (e := estimates(archive, floor, s, in_nb[nb]))}}

    # --- 30-day stats & highlights ---
    recent = [e for e in events if e["date"] > cutoff30]
    stats30 = Counter(e["kind"] for e in recent)
    last_events = [e for e in events if e["date"] == last_date]
    cuts = [e for e in last_events if e["kind"] == "cut"]
    news = [e for e in last_events if e["kind"] == "new"]
    highlights = {
        "biggest_cut": min(cuts, key=lambda e: e["delta"], default=None),
        "new_low": min((e for e in cuts if e.get("lowest_yet")), key=lambda e: e["price"], default=None),
        "cheapest_new": min(news, key=lambda e: e["price"], default=None),
    }

    # --- neighborhood medians now ---
    nb_rows: dict[str, list] = defaultdict(list)
    for r in last_rows.values():
        nb_rows[r.get("neighborhood") or "Other"].append(r)
    nb_now = {nb: medians_by_size(rs) for nb, rs in nb_rows.items()}
    nb_now_counts = {nb: len(rs) for nb, rs in nb_rows.items()}

    # --- buildings ---
    buildings = []
    by_building_now: dict[str, list] = defaultdict(list)
    for r in last_rows.values():
        by_building_now[r["building_id"]].append(r)
    by_building_prev: dict[str, list] = defaultdict(list)
    for r in (prev_week_rows or {}).values():
        by_building_prev[r["building_id"]].append(r)
    for bid, b in registry.items():
        now_rows = by_building_now.get(bid, [])
        b_units = sorted((k for k, u in units.items() if u["b"] == bid), key=lambda k: (units[k]["now"] is None, units[k]["now"] or 0))
        b_events = [e for e in recent if e["building_id"] == bid]
        left = sorted((k for k in b_units if not units[k]["active"]), key=lambda k: units[k]["last"], reverse=True)
        rented = [k for k in left if gone.get(k) != "unlisted"]
        unlisted = [k for k in left if gone.get(k) == "unlisted"]
        med_now = medians_by_size(now_rows)
        med_prev = medians_by_size(by_building_prev.get(bid, [])) if prev_week_rows is not None else {s: None for s in SIZES}
        nb_med = nb_now.get(b.get("neighborhood"), {})
        buildings.append({
            "id": bid, "slug": b["slug"], "name": b["name"], "address": b["address"], "lat": b["lat"], "lng": b["lng"],
            "nb": b.get("neighborhood"), "url": b["url"], "first_seen": b.get("first_seen"), "single": b.get("single", False),
            "units_now": len(now_rows), "min_price": min((r["price"] for r in now_rows), default=None),
            "stats30": {k: sum(1 for e in b_events if e["kind"] == k) for k in ("cut", "increase", "rented", "unlisted", "new")},
            "med": med_now, "med_prev": med_prev, "nb_med": nb_med,
            # Net like-for-like price change over the last 30 days, among apartments still listed.
            "net30": sum(e["delta"] for e in b_events if e["kind"] in ("cut", "increase") and units[e["unit_key"]]["active"]),
            "floor": floor.get(bid, []),
            "units": b_units, "rented": rented[:10], "unlisted": unlisted,
            "sizes": Counter(size_of(r.get("beds")) for r in now_rows),
        })
    buildings.sort(key=lambda b: (NEIGHBORHOOD_ORDER.index(b["nb"]) if b["nb"] in NEIGHBORHOOD_ORDER else 99, b["name"]))

    db = {
        "meta": {"area": "Downtown Oakland", "first": dates[0], "last": last_date, "dates": dates,
                 "units_now": len(last_rows), "buildings_now": len(by_building_now), "cadence": "weekly",
                 "core_neighborhoods": CORE_NEIGHBORHOODS,
                 "neighborhoods": [n for n in NEIGHBORHOOD_ORDER if n in nb_now],
                 # Tracked-area boxes for the map: [west, south, east, north].
                 "archive": [{"date": a["date"], "source": a["source"], "site": a.get("site", "zillow"), "url": a["url"], "buildings": len(a["buildings"])} for a in archive],
                 "areas": [{"name": n, "box": [w, s_, e, n_]} for n, w, s_, e, n_ in NEIGHBORHOODS]},
        "series": series, "series_all": series_all, "series_nb": series_nb, "series_est": series_est, "counts": counts_series,
        "stats30": {k: stats30.get(k, 0) for k in ("cut", "increase", "rented", "unlisted", "new", "relisted")},
        "highlights": highlights, "nb_now": nb_now, "nb_counts": nb_now_counts,
        "events": events, "buildings": buildings, "units": units,
        # Keep existing links to superseded feed IDs working.
        "unit_aliases": {raw: key for raw, key in index.by_feed.items() if raw not in units},
    }
    SITE_DATA.parent.mkdir(parents=True, exist_ok=True)
    SITE_DATA.write_text(json.dumps(db, separators=(",", ":"), ensure_ascii=False))
    log.info("wrote %s (%.1f KB): %d units, %d buildings, %d events", SITE_DATA, SITE_DATA.stat().st_size / 1024, len(units), len(buildings), len(events))
    return db


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    build()
