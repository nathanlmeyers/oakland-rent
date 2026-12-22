from scraper.events import diff_events, unit_histories


def snap(date, **units):
    return (date, {k: {"unit_key": k, "building_id": k.split(":")[0], "price": p} for k, p in units.items()})


def kinds(evs, kind):
    return [e for e in evs if e["kind"] == kind]


def test_first_snapshot_is_all_new():
    evs = diff_events([snap("2026-10-15", **{"B:1": 3000, "B:2": 3500})])
    assert {e["kind"] for e in evs} == {"new"} and len(evs) == 2 and all(e["baseline"] for e in evs)


def test_cut_increase_rented_relisted_and_lowest_yet():
    s = [
        snap("2026-10-15", **{"B:1": 3000, "B:2": 3500, "B:3": 2000}),
        snap("2026-10-22", **{"B:1": 2900, "B:2": 3600}),            # B:1 cut (lowest), B:2 up, B:3 rented
        snap("2026-10-29", **{"B:1": 2950, "B:2": 3600, "B:3": 2100}),  # B:1 up, B:3 relisted
        snap("2026-11-05", **{"B:1": 2920, "B:2": 3600, "B:3": 2100}),  # B:1 cut, NOT lowest yet (2900 seen)
    ]
    evs = diff_events(s)
    cuts = kinds(evs, "cut")
    assert [(c["date"], c["from"], c["price"], c["lowest_yet"]) for c in cuts] == [
        ("2026-10-22", 3000, 2900, True),
        ("2026-11-05", 2950, 2920, False),
    ]
    assert [(e["date"], e["unit_key"]) for e in kinds(evs, "increase")] == [("2026-10-22", "B:2"), ("2026-10-29", "B:1")]
    rented = kinds(evs, "rented")
    assert len(rented) == 1 and rented[0]["unit_key"] == "B:3" and rented[0]["last_seen"] == "2026-10-15"
    assert [e["unit_key"] for e in kinds(evs, "relisted")] == ["B:3"]
    assert unit_histories(s)["B:1"] == [("2026-10-15", 3000), ("2026-10-22", 2900), ("2026-10-29", 2950), ("2026-11-05", 2920)]


def test_units_in_a_newly_tracked_neighborhood_are_baseline():
    def rows(date, *units):
        return (date, {k: {"unit_key": k, "building_id": k.split(":")[0], "price": p, "neighborhood": nb} for k, p, nb in units})

    evs = diff_events([
        rows("2026-12-10", ("B:1", 3000, "Downtown")),
        rows("2026-12-14", ("B:1", 3000, "Downtown"), ("B:2", 3100, "Downtown"), ("W:1", 2000, "West Oakland")),
        rows("2026-12-21", ("B:1", 3000, "Downtown"), ("B:2", 3100, "Downtown"), ("W:1", 2000, "West Oakland"), ("W:2", 2100, "West Oakland")),
    ])
    new = {(e["date"], e["unit_key"]): e.get("baseline", False) for e in kinds(evs, "new")}
    assert new == {
        ("2026-12-10", "B:1"): True,   # first snapshot
        ("2026-12-14", "B:2"): False,  # real new listing in an area already tracked
        ("2026-12-14", "W:1"): True,   # West Oakland's first snapshot
        ("2026-12-21", "W:2"): False,  # real new listing once the area has a baseline
    }


def test_building_that_stops_publishing_units_is_unlisted_not_rented():
    s = [
        snap("2026-12-14", **{"A:1": 2600, "A:2": 3300, "B:1": 2000, "B:2": 2100, "C:1": 1900}),
        snap("2026-12-21", **{"X:1": 1000}),
        snap("2026-12-28", **{"X:1": 1000, "A:1": 2600}),
    ]
    evs = diff_events(s, {"A": ["2026-12-21"], "C": ["2026-12-21"]})
    assert {e["unit_key"] for e in kinds(evs, "unlisted")} == {"A:1", "A:2"}
    # B's page was offline, and C only had one unit to begin with.
    assert {e["unit_key"] for e in kinds(evs, "rented")} == {"B:1", "B:2", "C:1"}
    assert [e["unit_key"] for e in kinds(evs, "relisted")] == ["A:1"]
