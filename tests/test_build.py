import json

import scraper.build as build_mod


def write_snap(d, path, rows):
    (path / f"{d}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))


def row(d, key, price, beds=1, nb="Downtown", bid="B1"):
    return {"date": d, "source": "zillow", "building_id": bid, "neighborhood": nb, "unit_key": key, "unit_number": key.split(":")[1],
            "beds": beds, "baths": 1, "sqft": 700, "price": price, "base_rent": price - 6, "fees_min": 6,
            "special_offers": [], "available_from": None, "lease_term": None, "url": "https://example.test"}


def test_build_two_snapshots(tmp_path, monkeypatch):
    snaps = tmp_path / "snapshots"
    snaps.mkdir()
    reg = [{"id": "B1", "slug": "b1", "name": "B1", "address": "1 Main", "lat": 37.8, "lng": -122.27, "neighborhood": "Downtown", "url": "u", "first_seen": "2026-10-15"},
           {"id": "B2", "slug": "b2", "name": "B2", "address": "2 Main", "lat": 37.81, "lng": -122.26, "neighborhood": "Uptown", "url": "u", "first_seen": "2026-10-15"}]
    (tmp_path / "buildings.json").write_text(json.dumps(reg))
    write_snap("2026-10-15", snaps, [row("2026-10-15", "B1:1", 3000), row("2026-10-15", "B1:2", 4000, beds=2), row("2026-10-15", "B2:1", 2500, beds=0, nb="Uptown", bid="B2")])
    write_snap("2026-10-22", snaps, [row("2026-10-22", "B1:1", 2800), row("2026-10-22", "B2:1", 2600, beds=0, nb="Uptown", bid="B2"), row("2026-10-22", "B2:2", 2400, beds=0, nb="Uptown", bid="B2")])
    out = tmp_path / "db.json"
    monkeypatch.setattr(build_mod, "SNAPSHOT_DIR", snaps)
    monkeypatch.setattr(build_mod, "BUILDINGS_FILE", tmp_path / "buildings.json")
    monkeypatch.setattr(build_mod, "SITE_DATA", out)
    arch = tmp_path / "archive"
    arch.mkdir()
    (arch / "2026-10-18.json").write_text(json.dumps({"date": "2026-10-18", "source": "wayback", "url": "https://web.archive.org/x",
                                                      "buildings": [{"id": "B1", "from": {"1": 2950}, "avail": 2}]}))
    monkeypatch.setattr(build_mod, "ARCHIVE_DIR", arch)
    db = build_mod.build()
    assert db["meta"]["dates"] == ["2026-10-15", "2026-10-22"] and db["meta"]["units_now"] == 3
    assert db["series"]["2026-10-15"]["all"] == 3000 and db["series"]["2026-10-22"]["1"] == 2800
    assert db["stats30"] == {"cut": 1, "increase": 1, "rented": 1, "new": 1, "relisted": 0}  # baseline units are not "new"
    assert db["highlights"]["biggest_cut"]["unit_key"] == "B1:1" and db["highlights"]["cheapest_new"]["unit_key"] == "B2:2"
    u = db["units"]["B1:2"]
    assert u["active"] is False and u["now"] is None and u["last"] == "2026-10-15"
    b1 = next(b for b in db["buildings"] if b["id"] == "B1")
    assert b1["units_now"] == 1 and b1["rented"] == ["B1:2"] and b1["med_prev"]["1"] == 3000 and b1["med"]["1"] == 2800
    assert db["nb_now"]["Uptown"]["0"] == 2500
    # lowest asking by size per date, with the archived point slotted in between the two snapshots
    assert b1["floor"] == [["2026-10-15", {"1": 3000, "2": 4000}, ""], ["2026-10-18", {"1": 2950}, "wayback"], ["2026-10-22", {"1": 2800}, ""]]
    assert db["meta"]["archive"] == [{"date": "2026-10-18", "source": "wayback", "url": "https://web.archive.org/x", "buildings": 1}]
    assert db["series"]["2026-10-22"]["1"] == 2800 and "2026-10-18" not in db["series"]   # archived points never enter the medians
    assert b1["net30"] == -200                                   # B1:1 fell 3000 -> 2800; the rented unit is ignored
    assert next(b for b in db["buildings"] if b["id"] == "B2")["net30"] == 100
    assert {a["name"] for a in db["meta"]["areas"]} >= {"Downtown", "West Oakland", "MacArthur"}
    assert all(len(a["box"]) == 4 and a["box"][0] < a["box"][2] and a["box"][1] < a["box"][3] for a in db["meta"]["areas"])
    assert json.loads(out.read_text())["meta"]["last"] == "2026-10-22"


def test_headline_series_ignores_areas_outside_the_core(tmp_path, monkeypatch):
    snaps = tmp_path / "snapshots"
    snaps.mkdir()
    reg = [{"id": "B1", "slug": "b1", "name": "B1", "address": "1 Main", "lat": 37.8, "lng": -122.27, "neighborhood": "Downtown", "url": "u", "first_seen": "2026-12-10"},
           {"id": "W1", "slug": "w1", "name": "W1", "address": "9 Wood", "lat": 37.81, "lng": -122.29, "neighborhood": "West Oakland", "url": "u", "first_seen": "2026-12-14"}]
    (tmp_path / "buildings.json").write_text(json.dumps(reg))
    write_snap("2026-12-10", snaps, [row("2026-12-10", "B1:1", 3000)])
    write_snap("2026-12-14", snaps, [row("2026-12-14", "B1:1", 3000), row("2026-12-14", "W1:1", 1000, nb="West Oakland", bid="W1"),
                                     row("2026-12-14", "W1:2", 1200, nb="West Oakland", bid="W1")])
    monkeypatch.setattr(build_mod, "SNAPSHOT_DIR", snaps)
    monkeypatch.setattr(build_mod, "BUILDINGS_FILE", tmp_path / "buildings.json")
    monkeypatch.setattr(build_mod, "SITE_DATA", tmp_path / "db.json")
    monkeypatch.setattr(build_mod, "ARCHIVE_DIR", tmp_path / "no-archive")
    db = build_mod.build()
    assert db["series"]["2026-12-14"]["all"] == 3000            # not dragged down by the added area
    assert db["series_all"]["2026-12-14"]["all"] == 1200        # "Everything" does include it
    assert db["series_all"]["2026-12-10"]["all"] == 3000
    assert db["nb_now"]["West Oakland"]["1"] == 1100 and db["meta"]["units_now"] == 3
    assert "West Oakland" in db["meta"]["neighborhoods"]
    assert db["stats30"]["new"] == 0                            # the added area's units are a baseline
