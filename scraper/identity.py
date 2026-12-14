"""Resolve Zillow feed IDs to stable, building-specific apartment histories."""
from __future__ import annotations

import logging
from collections.abc import Iterable

log = logging.getLogger("identity")
ATTRIBUTES = ("unit_number", "beds", "baths", "sqft")


def signature(row: dict) -> tuple | None:
    """Only match across different feed IDs when all identifying fields are known."""
    attrs = tuple(row.get(field) for field in ATTRIBUTES)
    if not attrs[0] or None in attrs:
        return None
    return (row["building_id"], *attrs)


class UnitIndex:
    """Keep the first observed key when the provider changes IDs. Process oldest first."""

    def __init__(self):
        self.by_signature: dict[tuple, str] = {}
        self.by_feed: dict[str, str] = {}
        self.attributes: dict[str, dict] = {}

    def reconcile(self, date: str, rows: Iterable[dict]) -> dict[str, dict]:
        result = {}
        for row in rows:
            raw = row["unit_key"]
            sig = signature(row)
            previous = self.by_feed.get(raw)
            known = self.attributes.get(previous, {})
            attrs = {k: row[k] for k in ATTRIBUTES if row.get(k) is not None}
            conflicts = [k for k, v in attrs.items() if k in known and known[k] != v]
            if conflicts:
                log.warning("%s: conflicting %s for %s", date, ", ".join(conflicts), raw)
                # A square-footage correction alone on a numbered unit needn't break its history.
                if conflicts != ["sqft"] or not attrs.get("unit_number"):
                    previous = None

            key = self.by_signature.get(sig) if sig else None
            if key is None:
                key = previous or (raw if raw not in self.attributes else f"{raw}~{date}")
            self.by_feed[raw] = key
            if key in result:
                if signature(result[key]) != sig:
                    raise ValueError(f"ambiguous identity {key} on {date}")
                if result[key]["price"] != row["price"]:
                    raise ValueError(f"conflicting prices for {key} on {date}")
                log.warning("duplicate listing %s and %s on %s", key, raw, date)
                continue
            if sig:
                self.by_signature[sig] = key
            self.attributes.setdefault(key, {}).update(attrs)
            result[key] = {**row, "unit_key": key}
        return result
