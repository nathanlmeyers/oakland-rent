"""Zillow adapter: discover buildings in a bounding box and parse per-unit prices from building pages.

Both page types embed a `__NEXT_DATA__` JSON blob; no HTML parsing beyond locating that script tag.
"""
from __future__ import annotations

import json
import re
import urllib.parse
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable

BASE = "https://www.zillow.com"
_NEXT_DATA_RE = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
_BUILDING_ID_RE = re.compile(r"/apartments/[^/]+/[^/]+/([A-Za-z0-9]+)/?")
_SHORT_BUILDING_ID_RE = re.compile(r"/b/[^/?#]+-([A-Za-z0-9]+)/?(?:[?#]|$)")


@dataclass
class Card:
    """One search-result card: either a building (many units) or a single listing."""

    zpid: str | None
    detail_url: str
    is_building: bool
    building_id: str | None
    name: str | None
    address: str
    lat: float | None
    lng: float | None
    availability_count: int | None = None
    price: int | None = None
    beds: float | None = None
    baths: float | None = None
    sqft: int | None = None


@dataclass
class Unit:
    unit_key: str
    unit_number: str | None
    beds: float | None
    baths: float | None
    sqft: int | None
    price: int | None
    base_rent: int | None
    fees_min: int | None
    special_offers: list[str] = field(default_factory=list)
    available_from: str | None = None
    lease_term: str | None = None


@dataclass
class Building:
    building_id: str
    name: str
    address: str
    lat: float | None
    lng: float | None
    url: str
    unit_count: int | None
    units: list[Unit]
    advertised: bool = False  # the page still markets floor plans, whether or not it lists units
    feed: str | None = None  # leasing platform that supplies the listing, e.g. "RentCafe" or "Appfolio"


def next_data(html: str) -> dict[str, Any]:
    m = _NEXT_DATA_RE.search(html)
    if not m:
        raise ValueError("no __NEXT_DATA__ in page")
    return json.loads(m.group(1))


def _find(obj: Any, key: str) -> Iterable[Any]:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key:
                yield v
            yield from _find(v, key)
    elif isinstance(obj, list):
        for v in obj:
            yield from _find(v, key)


def building_id_from_url(url: str) -> str | None:
    m = _BUILDING_ID_RE.search(url or "") or _SHORT_BUILDING_ID_RE.search(url or "")
    return m.group(1) if m else None


def search_url(bbox: dict[str, float], page: int = 1) -> str:
    state = {
        "mapBounds": bbox,
        "isMapVisible": True,
        "isListVisible": True,
        "mapZoom": 15,
        "filterState": {
            "fr": {"value": True},
            "fsba": {"value": False},
            "fsbo": {"value": False},
            "nc": {"value": False},
            "cmsn": {"value": False},
            "auc": {"value": False},
            "fore": {"value": False},
        },
        "pagination": {"currentPage": page},
    }
    return f"{BASE}/oakland-ca/rentals/?searchQueryState=" + urllib.parse.quote(json.dumps(state, separators=(",", ":")))


def parse_search(html: str) -> tuple[list[Card], int]:
    """Return (cards, total_pages)."""
    d = next_data(html)
    results = next(_find(d, "listResults"), None)
    if results is None:
        raise ValueError("no listResults in search page")
    total_pages = next(_find(d, "totalPages"), 1) or 1
    cards: list[Card] = []
    for r in results:
        url = r.get("detailUrl") or ""
        if url.startswith("/"):
            url = BASE + url
        ll = r.get("latLong") or {}
        cards.append(
            Card(
                zpid=str(r.get("zpid")) if r.get("zpid") else None,
                detail_url=url,
                is_building=bool(r.get("isBuilding")),
                building_id=building_id_from_url(url),
                name=r.get("buildingName"),
                address=r.get("address") or "",
                lat=ll.get("latitude"),
                lng=ll.get("longitude"),
                availability_count=r.get("availabilityCount"),
                price=_int(r.get("unformattedPrice")),
                beds=_num(r.get("beds")),
                baths=_num(r.get("baths")),
                sqft=_int(r.get("area")),
            )
        )
    return cards, int(total_pages)


def _int(v: Any) -> int | None:
    try:
        return int(round(float(v))) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _num(v: Any) -> float | None:
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _ms_to_date(ms: Any) -> str | None:
    try:
        if not ms or int(ms) <= 0:
            return None
        return datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc).date().isoformat()
    except (TypeError, ValueError, OSError):
        return None


_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-", re.I)


def _unit_number(label: Any, ident: Any) -> str | None:
    """Human unit label; feed ids that are UUIDs or long hashes are not shown."""
    raw = str(label or ident or "").replace("Unit ", "").strip()
    if not raw or _UUID_RE.match(raw) or len(raw) > 8:
        return None
    return raw


_CONCESSION_RE = re.compile(r"free|\$|% off|off\b|credit|waive|discount|special|reduced|save", re.I)


def _offers(v: Any) -> list[str]:
    """Special-offer strings that describe an actual concession (not a welcome blurb)."""
    out: list[str] = []
    if isinstance(v, list):
        for o in v:
            if isinstance(o, dict):
                txt = o.get("description") or o.get("title") or o.get("text")
                if txt:
                    out.append(str(txt).strip())
            elif isinstance(o, str):
                out.append(o.strip())
    return [o for o in out if _CONCESSION_RE.search(o)]


def parse_building(html: str, url: str) -> Building:
    d = next_data(html)
    b = next(_find(d, "building"), None)
    if not isinstance(b, dict):
        raise ValueError("no building in page")
    # An offline building can explicitly have null floorPlans. A missing field
    # means the page format is incomplete or has changed.
    if "floorPlans" not in b or (b["floorPlans"] is None and b.get("buildingType") != "OFFLINE"):
        raise ValueError("missing floorPlans in building")
    bid = building_id_from_url(b.get("bdpUrl") or url) or building_id_from_url(url)
    if not bid:
        raise ValueError(f"cannot derive building id from {url}")
    building_offers = _offers(b.get("specialOffers"))
    units: list[Unit] = []
    for fp in b.get("floorPlans") or []:
        fp_offers = _offers(fp.get("unitSpecialOffers")) or building_offers
        for u in fp.get("units") or []:
            ident = u.get("feedModelId") or u.get("unitNumber")
            if not ident:
                raise ValueError(f"missing unit identifier in {bid}")
            price = _int(u.get("price")) or _int(u.get("minPrice"))
            if not price:
                raise ValueError(f"missing price for {bid}:{ident}")
            units.append(
                Unit(
                    unit_key=f"{bid}:{ident}",
                    unit_number=_unit_number(u.get("unitNumber"), ident),
                    beds=_num(u.get("beds", fp.get("beds"))),
                    baths=_num(u.get("baths", fp.get("baths"))),
                    sqft=_int(u.get("sqft") or fp.get("sqft")),
                    price=price,
                    base_rent=_int(u.get("baseRent")),
                    fees_min=_int(u.get("totalRequiredMonthlyMinFee")),
                    special_offers=_offers(u.get("specialOffers")) or fp_offers,
                    available_from=_ms_to_date(u.get("availableFrom")),
                    lease_term=(u.get("leaseTermDetail") or {}).get("leaseTerm") if isinstance(u.get("leaseTermDetail"), dict) else fp.get("leaseTerm"),
                )
            )
    # de-duplicate units that appear under several floor plans
    seen: dict[str, Unit] = {}
    for unit in units:
        previous = seen.setdefault(unit.unit_key, unit)
        if any(getattr(previous, field) != getattr(unit, field)
               for field in ("unit_number", "beds", "baths", "sqft", "price")):
            raise ValueError(f"conflicting offers for {unit.unit_key}")
    units = list(seen.values())
    return Building(
        building_id=bid,
        name=b.get("buildingName") or b.get("fullAddress") or bid,
        address=b.get("fullAddress") or "",
        lat=b.get("latitude"),
        lng=b.get("longitude"),
        url=BASE + (b.get("bdpUrl") or url.replace(BASE, "")),
        unit_count=_int(b.get("unitCount") or next(_find(d, "unitCount"), None)),
        units=units,
        advertised=b.get("buildingType") != "OFFLINE" and bool(b.get("floorPlans")),
        feed=b["rentalFeedId"].strip() or None if isinstance(b.get("rentalFeedId"), str) else None,
    )
