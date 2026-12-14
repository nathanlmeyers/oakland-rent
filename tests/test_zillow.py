from pathlib import Path

from scraper.zillow import building_id_from_url, parse_building, parse_search, search_url

FIX = Path(__file__).parent / "fixtures"


def test_parse_search_cards():
    cards, pages = parse_search((FIX / "zillow_search.html").read_text())
    assert pages == 7 and len(cards) == 41
    b = next(c for c in cards if c.building_id == "CjgHgV")
    assert b.is_building and b.name == "Webster Eleven" and b.availability_count == 29
    assert b.detail_url.startswith("https://www.zillow.com/apartments/")
    s = next(c for c in cards if not c.is_building)
    assert s.price and s.zpid and s.lat


def test_parse_building_units():
    b = parse_building((FIX / "zillow_building.html").read_text(), "https://www.zillow.com/apartments/oakland-ca/webster-eleven/CjgHgV/")
    assert b.building_id == "CjgHgV" and b.name == "Webster Eleven" and b.lat and b.lng
    assert len(b.units) == 29 and len({u.unit_key for u in b.units}) == 29
    u = b.units[0]
    assert u.unit_key == "CjgHgV:0-321" and u.price == 2465 and u.base_rent == 2459 and u.sqft == 438 and u.beds == 0
    assert u.available_from == "2026-11-15"
    assert all(u.available_from != "1970-01-01" for u in b.units)


def test_unit_number_hides_feed_ids():
    from scraper.zillow import _unit_number
    assert _unit_number("Unit 0-321", "0-321") == "0-321"
    assert _unit_number(None, "dad04366-5a0b-11f1-a2b1-0264c535cba1") is None
    assert _unit_number("#4", "4") == "#4"


def test_offers_keep_only_concessions():
    from scraper.zillow import _offers
    assert _offers([{"description": "Welcome to The Alfred! Tour today."}]) == []
    assert _offers([{"description": "Up to 4 Weeks Free on select homes"}, "$500 off first month"]) == ["Up to 4 Weeks Free on select homes", "$500 off first month"]


def test_helpers():
    assert building_id_from_url("/apartments/oakland-ca/the-lark/Cj6s4j/") == "Cj6s4j"
    assert building_id_from_url("https://www.zillow.com/homedetails/123-Main-St/456_zpid/") is None
    url = search_url({"west": -122.28, "south": 37.79, "east": -122.25, "north": 37.82}, page=3)
    assert "currentPage%22%3A3" in url and url.startswith("https://www.zillow.com/oakland-ca/rentals/")
