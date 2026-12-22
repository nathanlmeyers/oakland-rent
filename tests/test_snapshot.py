import json

import scraper.snapshot as snap
from scraper.zillow import Building, Card


def card(bid):
    return Card(None, f"https://example.test/apartments/oakland-ca/x/{bid}/", True, bid, bid, "1 Main", 37.8, -122.27)


def building(c):
    return Building(c.building_id, c.name, c.address, c.lat, c.lng, c.detail_url, 1, [])


def test_unfetched_pages_are_retried_and_unusable_ones_are_not():
    calls, waits = [], []

    def fetch(c):
        calls.append(c.building_id)
        if c.building_id == "FLAKY" and calls.count("FLAKY") == 1:
            return None          # rate limited the first time
        if c.building_id == "DOWN":
            return None          # never comes back
        if c.building_id == "BROKEN":
            return False         # fetched, but the page is unusable
        return building(c)

    got, unfetched = snap.fetch_buildings([card("OK"), card("FLAKY"), card("DOWN"), card("BROKEN")], fetch,
                                          passes=2, wait_s=5, sleep=waits.append)
    assert set(got) == {card("OK").detail_url, card("FLAKY").detail_url}
    assert [c.building_id for c in unfetched] == ["DOWN"]
    assert calls.count("OK") == 1 and calls.count("FLAKY") == 2 and calls.count("DOWN") == 3 and calls.count("BROKEN") == 1
    assert waits == [5, 5]


def test_no_retry_pause_when_everything_arrives(monkeypatch):
    waits = []
    got, unfetched = snap.fetch_buildings([card("A"), card("B")], building, sleep=waits.append)
    assert len(got) == 2 and not unfetched and not waits


def test_previous_building_ids_uses_latest_earlier_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(snap, "SNAPSHOT_DIR", tmp_path)
    assert snap.previous_building_ids("2026-12-21") == set()
    (tmp_path / "2026-12-10.jsonl").write_text(json.dumps({"building_id": "OLD"}) + "\n")
    (tmp_path / "2026-12-14.jsonl").write_text(json.dumps({"building_id": "A"}) + "\n" + json.dumps({"building_id": "B"}) + "\n")
    (tmp_path / "2026-12-21.jsonl").write_text(json.dumps({"building_id": "TODAY"}) + "\n")
    assert snap.previous_building_ids("2026-12-21") == {"A", "B"}


def test_previously_listed_building_failure_blocks_even_when_minimum_met(tmp_path, monkeypatch):
    monkeypatch.setattr(snap, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(snap, "BUILDINGS_FILE", tmp_path / "buildings.json")
    (tmp_path / "2026-12-10.jsonl").write_text('{"building_id": "BROKEN"}\n')
    single = Card("123", "https://example.test/123", False, None, None, "2 Main", 37.8, -122.27, price=2000)
    monkeypatch.setattr(snap, "discover", lambda use_cache: [card("BROKEN"), single])
    monkeypatch.setattr(snap, "fetch_html", lambda *args, **kwargs: "<html>missing building data</html>")
    assert snap.run(today="2026-12-14", min_units=1) == 1
    assert not (tmp_path / "2026-12-14.jsonl").exists()
    assert not snap.BUILDINGS_FILE.exists()

    # An exhausted network retry is also unsafe. Preserve any valid run from earlier today.
    same_day = tmp_path / "2026-12-14.jsonl"
    same_day.write_text('{"building_id": "DOWN"}\n')
    monkeypatch.setattr(snap, "discover", lambda use_cache: [card("DOWN"), single])
    monkeypatch.setattr(snap, "fetch_buildings", lambda cards, fetch: ({}, cards))
    assert snap.run(today="2026-12-14", min_units=1) == 1
    assert same_day.read_text() == '{"building_id": "DOWN"}\n'
    assert not snap.BUILDINGS_FILE.exists()


def test_confirmed_empty_building_can_leave_feed(tmp_path, monkeypatch):
    monkeypatch.setattr(snap, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(snap, "BUILDINGS_FILE", tmp_path / "buildings.json")
    (tmp_path / "2026-12-10.jsonl").write_text('{"building_id": "B"}\n')
    monkeypatch.setattr(snap, "discover", lambda use_cache: [card("B")])
    html = '<script id="__NEXT_DATA__">{"building":{"buildingType":"OFFLINE","floorPlans":null}}</script>'
    monkeypatch.setattr(snap, "fetch_html", lambda *args, **kwargs: html)
    assert snap.run(today="2026-12-14", min_units=0) == 0
    assert (tmp_path / "2026-12-14.jsonl").read_text() == ""


def test_advertised_building_without_units_is_recorded_as_unlisted(tmp_path, monkeypatch):
    monkeypatch.setattr(snap, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(snap, "BUILDINGS_FILE", tmp_path / "buildings.json")
    (tmp_path / "2026-12-14.jsonl").write_text('{"building_id": "HIDDEN"}\n{"building_id": "OFF"}\n')
    monkeypatch.setattr(snap, "discover", lambda use_cache: [card("HIDDEN"), card("OFF"), card("ALWAYSEMPTY")])
    page = '<script id="__NEXT_DATA__">{"building":%s}</script>'
    live = page % '{"buildingType":"FOR_RENT","floorPlans":[{"beds":1,"units":null}]}'
    off = page % '{"buildingType":"OFFLINE","floorPlans":null}'
    monkeypatch.setattr(snap, "fetch_html", lambda url, **kwargs: off if "/OFF/" in url else live)

    def dates():
        return {b["id"]: b.get("unlisted_dates") for b in json.loads(snap.BUILDINGS_FILE.read_text())}

    assert snap.run(today="2026-12-21", min_units=0) == 0
    assert dates() == {"HIDDEN": ["2026-12-21"], "OFF": None, "ALWAYSEMPTY": None}

    # A second run on the same day that does find units takes the mark back.
    live = page % '{"buildingType":"FOR_RENT","floorPlans":[{"beds":1,"units":[{"unitNumber":"1","price":2000}]}]}'
    assert snap.run(today="2026-12-21", min_units=0) == 0
    assert dates()["HIDDEN"] is None


def test_leasing_platform_is_kept_in_the_registry(tmp_path, monkeypatch):
    monkeypatch.setattr(snap, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(snap, "BUILDINGS_FILE", tmp_path / "buildings.json")
    monkeypatch.setattr(snap, "discover", lambda use_cache: [card("B")])
    page = '<script id="__NEXT_DATA__">{"building":%s}</script>'
    html = page % '{"rentalFeedId":"RentCafe","floorPlans":[{"beds":1,"units":[{"unitNumber":"1","price":2000}]}]}'
    monkeypatch.setattr(snap, "fetch_html", lambda *args, **kwargs: html)

    def feed():
        return json.loads(snap.BUILDINGS_FILE.read_text())[0].get("feed")

    assert snap.run(today="2026-12-21", min_units=0) == 0
    assert feed() == "RentCafe"

    # A page that names no feed, such as an offline building, leaves the last one in place.
    html = page % '{"buildingType":"OFFLINE","floorPlans":null}'
    assert snap.run(today="2026-12-28", min_units=0) == 0
    assert feed() == "RentCafe"
