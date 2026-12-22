from pathlib import Path

import pytest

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


def test_parse_building_reads_the_leasing_platform():
    page = '<script id="__NEXT_DATA__">{"building":{"floorPlans":[]%s}}</script>'
    url = "/apartments/oakland-ca/test/B/"
    assert parse_building(page % ',"rentalFeedId":"RentCafe"', url).feed == "RentCafe"
    assert parse_building(page % ',"rentalFeedId":null', url).feed is None
    assert parse_building(page % "", url).feed is None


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


def test_short_building_urls_and_missing_floor_plans():
    url = "https://www.zillow.com/b/the-landing-at-jack-london-square-apartments-oakland-ca-5XjDCj/"
    assert building_id_from_url(url) == "5XjDCj"
    assert building_id_from_url("/b/building/37.81263,-122.27845_ll/") is None
    with pytest.raises(ValueError, match="floorPlans"):
        parse_building('<script id="__NEXT_DATA__">{"building":{"buildingName":"Landing"}}</script>', url)
    with pytest.raises(ValueError, match="floorPlans"):
        parse_building('<script id="__NEXT_DATA__">{"building":{"buildingType":"FOR_RENT","floorPlans":null}}</script>', url)


def test_conflicting_offers_with_same_feed_id_fail_closed():
    html = """<script id="__NEXT_DATA__">{"building":{"floorPlans":[{"units":[
        {"feedModelId":"id","unitNumber":"102","price":3000},
        {"feedModelId":"id","unitNumber":"403","price":2000}]}]}}</script>"""
    with pytest.raises(ValueError, match="conflicting offers"):
        parse_building(html, "/apartments/oakland-ca/test/B/")


@pytest.mark.parametrize("unit", ['{"unitNumber":"101"}', '{"price":3000}'])
def test_incomplete_feed_is_not_a_confirmed_departure(unit):
    html = '<script id="__NEXT_DATA__">{"building":{"floorPlans":[{"units":[' + unit + ']}]}}</script>'
    with pytest.raises(ValueError, match="missing"):
        parse_building(html, "/apartments/oakland-ca/test/B/")
