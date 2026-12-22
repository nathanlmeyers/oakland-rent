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
    assert db["stats30"] == {"cut": 1, "increase": 1, "rented": 1, "unlisted": 0, "new": 1, "relisted": 0}  # baseline units are not "new"
    assert db["highlights"]["biggest_cut"]["unit_key"] == "B1:1" and db["highlights"]["cheapest_new"]["unit_key"] == "B2:2"
    u = db["units"]["B1:2"]
    assert u["active"] is False and u["now"] is None and u["last"] == "2026-10-15"
    b1 = next(b for b in db["buildings"] if b["id"] == "B1")
    assert b1["units_now"] == 1 and b1["rented"] == ["B1:2"] and b1["med_prev"]["1"] == 3000 and b1["med"]["1"] == 2800
    assert db["nb_now"]["Uptown"]["0"] == 2500
    # lowest asking by size per date, with the archived point slotted in between the two snapshots
    assert b1["floor"] == [["2026-10-15", {"1": 3000, "2": 4000}, ""], ["2026-10-18", {"1": 2950}, "wayback", "https://web.archive.org/x"], ["2026-10-22", {"1": 2800}, ""]]
    assert db["meta"]["archive"] == [{"date": "2026-10-18", "source": "wayback", "site": "zillow", "url": "https://web.archive.org/x", "buildings": 1}]
    assert db["series"]["2026-10-22"]["1"] == 2800 and "2026-10-18" not in db["series"]   # archived points never enter the medians
    assert db["series_est"] == {"core": {}, "all": {}, "nb": {}}   # one building is too few to estimate a median from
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


def test_archived_date_gets_an_estimated_median_between_its_neighbors(tmp_path, monkeypatch):
    snaps = tmp_path / "snapshots"
    snaps.mkdir()
    reg = [{"id": b, "slug": b.lower(), "name": b, "address": "1 Main", "lat": 37.8, "lng": -122.27, "neighborhood": "Downtown", "url": "u", "first_seen": "2026-10-15"} for b in ("B1", "B2")]
    (tmp_path / "buildings.json").write_text(json.dumps(reg))
    # Each building lists a cheap and a dear one-bed; the median one-bed is 3500 then 3150.
    write_snap("2026-10-15", snaps, [row("2026-10-15", "B1:1", 3000), row("2026-10-15", "B1:2", 4000), row("2026-10-15", "B2:1", 2000, bid="B2"), row("2026-10-15", "B2:2", 5000, bid="B2")])
    write_snap("2026-12-10", snaps, [row("2026-12-10", "B1:1", 2700), row("2026-12-10", "B1:2", 3600), row("2026-12-10", "B2:1", 1800, bid="B2"), row("2026-12-10", "B2:2", 4500, bid="B2")])
    arch = tmp_path / "archive"
    arch.mkdir()
    (arch / "2026-11-04.json").write_text(json.dumps({"date": "2026-11-04", "source": "wayback", "url": "https://web.archive.org/x",
                                                      "buildings": [{"id": "B1", "from": {"1": 2850}}, {"id": "B2", "from": {"1": 1900}}]}))
    monkeypatch.setattr(build_mod, "SNAPSHOT_DIR", snaps)
    monkeypatch.setattr(build_mod, "BUILDINGS_FILE", tmp_path / "buildings.json")
    monkeypatch.setattr(build_mod, "SITE_DATA", tmp_path / "db.json")
    monkeypatch.setattr(build_mod, "ARCHIVE_DIR", arch)
    monkeypatch.setattr(build_mod, "EST_MIN_BUILDINGS", 2)
    db = build_mod.build()
    assert db["series"]["2026-10-15"]["1"] == 3500 and db["series"]["2026-12-10"]["1"] == 3150
    # Lowest rents were 95% of October's and 105.6% of December's: 3500 * 0.95 = 3325 and 3150 * 1.0556 = 3325.
    assert db["series_est"]["core"] == {"2026-11-04": {"all": [3325, 3325, 3325, 2], "1": [3325, 3325, 3325, 2]}}
    assert db["series_est"]["all"] == db["series_est"]["core"] and db["series_est"]["nb"]["Downtown"] == db["series_est"]["core"]
    assert "2026-11-04" not in db["series"] and db["meta"]["dates"] == ["2026-10-15", "2026-12-10"]   # still not a snapshot
    # An archive that opts out still feeds each building's price table, but gets no estimated median.
    (arch / "2026-11-09.json").write_text(json.dumps({"date": "2026-11-09", "source": "wayback", "site": "trulia", "url": "https://web.archive.org/y", "median_estimate": False,
                                                      "buildings": [{"id": "B1", "from": {"1": 2800}, "url": "https://web.archive.org/y1"}, {"id": "B2", "from": {"1": 1850}}]}))
    db = build_mod.build()
    assert list(db["series_est"]["core"]) == ["2026-11-04"]
    b1 = next(b for b in db["buildings"] if b["id"] == "B1")
    assert b1["floor"][2] == ["2026-11-09", {"1": 2800}, "wayback", "https://web.archive.org/y1"]
    assert [a["site"] for a in db["meta"]["archive"]] == ["zillow", "trulia"]


def test_snapshot_gap_latest_change_and_most_recent_departures(tmp_path, monkeypatch):
    snaps = tmp_path / "snapshots"
    snaps.mkdir()
    monkeypatch.setattr(build_mod, "SNAPSHOT_DIR", snaps)
    monkeypatch.setattr(build_mod, "SITE_DATA", tmp_path / "db.json")
    monkeypatch.setattr(build_mod, "BUILDINGS_FILE", tmp_path / "registry.json")
    reg = [{"id": "B1", "slug": "b1", "name": "B1", "address": "1 Main", "lat": 37.8,
            "lng": -122.27, "neighborhood": "Downtown", "url": "u", "first_seen": "2026-10-15"}]
    build_mod.BUILDINGS_FILE.write_text(json.dumps(reg))
    first, second, third = "2026-10-15", "2026-12-10", "2026-12-14"
    write_snap(first, snaps, [row(first, f"B1:{i}", 3000) for i in range(13)])
    write_snap(second, snaps, [row(second, "B1:0", 2800), row(second, "B1:12", 3200)])
    rotated = {**row(third, "B1:0", 2800), "unit_key": "B1:new-id"}
    write_snap(third, snaps, [rotated, row(third, "B1:13", 2900)])
    db = build_mod.build()
    building = db["buildings"][0]
    assert building["med_prev"]["1"] is None
    assert len(building["rented"]) == 10 and building["rented"][0] == "B1:12"
    assert db["unit_aliases"] == {"B1:new-id": "B1:0"}
    assert db["units"]["B1:0"]["last_change"] == {"date": second, "from": 3000}
    assert "last_change" not in db["units"]["B1:13"]
    assert all(not e.get("baseline") for e in db["events"])
    assert [e["unit_key"] for e in db["events"] if e["kind"] == "new"] == ["B1:13"]


def test_unlisted_units_are_kept_out_of_rented(tmp_path, monkeypatch):
    snaps = tmp_path / "snapshots"
    snaps.mkdir()
    monkeypatch.setattr(build_mod, "SNAPSHOT_DIR", snaps)
    monkeypatch.setattr(build_mod, "SITE_DATA", tmp_path / "db.json")
    monkeypatch.setattr(build_mod, "BUILDINGS_FILE", tmp_path / "registry.json")
    monkeypatch.setattr(build_mod, "ARCHIVE_DIR", tmp_path / "no-archive")
    b = {"address": "1 Main", "lat": 37.8, "lng": -122.27, "neighborhood": "Downtown", "url": "u", "first_seen": "2026-12-07"}
    build_mod.BUILDINGS_FILE.write_text(json.dumps([{**b, "id": "B1", "slug": "b1", "name": "B1", "unlisted_dates": ["2026-12-21"]},
                                                    {**b, "id": "B2", "slug": "b2", "name": "B2"}]))
    write_snap("2026-12-07", snaps, [row("2026-12-07", f"B1:{i}", 3000) for i in (1, 2, 3)] + [row("2026-12-07", "B2:1", 2000, bid="B2")])
    write_snap("2026-12-14", snaps, [row("2026-12-14", f"B1:{i}", 3000) for i in (1, 2)] + [row("2026-12-14", "B2:1", 2000, bid="B2")])
    write_snap("2026-12-21", snaps, [row("2026-12-21", "B2:1", 2000, bid="B2")])
    db = build_mod.build()
    assert db["stats30"]["rented"] == 1 and db["stats30"]["unlisted"] == 2
    b1 = next(x for x in db["buildings"] if x["id"] == "B1")
    assert b1["rented"] == ["B1:3"] and sorted(b1["unlisted"]) == ["B1:1", "B1:2"]
    assert b1["stats30"]["rented"] == 1 and b1["stats30"]["unlisted"] == 2
