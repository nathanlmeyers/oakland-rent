"""Diff consecutive snapshots into per-unit price events.

Event kinds: new, cut, increase, rented (disappeared), unlisted (disappeared because the whole building
stopped publishing units while still advertising), relisted. `lowest_yet` marks a cut that is the
lowest price ever observed for that unit.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

from .identity import UnitIndex

UNLISTED_MIN_UNITS = 2  # a building's only listed unit leaving is an ordinary rental


def load_snapshots(snapshot_dir: Path, *, index: UnitIndex | None = None) -> list[tuple[str, dict[str, dict]]]:
    """Return [(date, {unit_key: row})] sorted by date."""
    index = index or UnitIndex()
    out = []
    for f in sorted(snapshot_dir.glob("*.jsonl")):
        with f.open() as lines:
            rows = (json.loads(line) for line in lines if line.strip())
            out.append((f.stem, index.reconcile(f.stem, rows)))
    return out


def unit_histories(snapshots: list[tuple[str, dict[str, dict]]]) -> dict[str, list[tuple[str, int]]]:
    hist: dict[str, list[tuple[str, int]]] = defaultdict(list)
    for d, rows in snapshots:
        for k, r in rows.items():
            hist[k].append((d, r["price"]))
    return hist


def diff_events(snapshots: list[tuple[str, dict[str, dict]]],
                unlisted: dict[str, list[str]] | None = None) -> list[dict]:
    """Compute events between each consecutive pair of snapshots (plus `new` for the first).

    `unlisted` maps a building id to the snapshot dates on which it was still advertised but had
    stopped publishing units.
    """
    unlisted = unlisted or {}
    events: list[dict] = []
    lowest: dict[str, int] = {}
    ever_seen: set[str] = set()
    prev: dict[str, dict] = {}
    prev_date: str | None = None
    covered: set[str | None] = set()  # neighborhoods that appeared in an earlier snapshot
    for d, rows in snapshots:
        # Units in the first snapshot, or in a neighborhood added to the tracked area since the last
        # one, are "new" only because tracking started there.
        added = {r.get("neighborhood") for r in rows.values()} - covered
        for k, r in rows.items():
            p = r["price"]
            base = {"date": d, "unit_key": k, "building_id": r["building_id"], "price": p}
            if r.get("neighborhood") in added:
                base["baseline"] = True
            if k in prev:
                old = prev[k]["price"]
                if p < old:
                    events.append({**base, "kind": "cut", "from": old, "lowest_yet": p < lowest.get(k, old)})
                elif p > old:
                    events.append({**base, "kind": "increase", "from": old})
            elif k in ever_seen:
                events.append({**base, "kind": "relisted"})
            else:
                events.append({**base, "kind": "new"})
            lowest[k] = min(lowest.get(k, p), p)
            ever_seen.add(k)
        if prev_date is not None:
            listed_before = Counter(r["building_id"] for r in prev.values())
            for k, r in prev.items():
                if k not in rows:
                    bid = r["building_id"]
                    withheld = d in unlisted.get(bid, ()) and listed_before[bid] >= UNLISTED_MIN_UNITS
                    events.append({"date": d, "unit_key": k, "building_id": r["building_id"], "price": r["price"],
                                   "kind": "unlisted" if withheld else "rented", "last_seen": prev_date})
        covered |= added
        prev, prev_date = rows, d
    return events
