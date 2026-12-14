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
