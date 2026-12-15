import json

import pytest

from scraper.events import diff_events, load_snapshots
from scraper.identity import UnitIndex


def listing(key, price=3000, **attrs):
    return {"building_id": key.split(":")[0], "unit_key": key, "unit_number": "0904",
            "beds": 0, "baths": 1, "sqft": 527, "price": price, **attrs}


def test_rotation_and_duplicate_across_real_snapshot_loader(tmp_path):
    for date, rows in [
        ("2026-10-15", [listing("B:0904", 3287)]),
        ("2026-12-10", [listing("B:39115736", 2929), listing("B:duplicate", 2929)]),
        ("2026-12-14", [listing("B:39115736", 2929, sqft=None)]),
    ]:
        (tmp_path / f"{date}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    snapshots = load_snapshots(tmp_path)
    assert all(list(rows) == ["B:0904"] for _, rows in snapshots)
    assert [(e["kind"], e["price"]) for e in diff_events(snapshots)] == [
        ("new", 3287), ("cut", 2929)]


@pytest.mark.parametrize("attrs", [
    {"unit_number": "403", "beds": 2, "sqft": 562},
    {"beds": 2, "baths": 2, "sqft": 705},
])
def test_reused_id_starts_a_separate_history(attrs, caplog):
    index = UnitIndex()
    snapshots = [(date, index.reconcile(date, [row])) for date, row in [
        ("2026-10-15", listing("B:id", 4500)),
        ("2026-12-10", listing("B:id", 2495, **attrs)),
        ("2026-12-14", listing("B:id", 2495, **attrs)),
    ]]
    assert "conflicting" in caplog.text
    assert snapshots[0][1].keys().isdisjoint(snapshots[1][1])
    assert snapshots[1][1].keys() == snapshots[2][1].keys()
    assert not any(e["kind"] in ("cut", "increase") for e in diff_events(snapshots))


def test_different_buildings_and_incomplete_data_do_not_match():
    index = UnitIndex()
    rows = [listing("B:a"), listing("C:a"), listing("B:b", unit_number=None),
            listing("B:c", unit_number=None), listing("B:d", sqft=None)]
    assert len(index.reconcile("2026-12-14", rows)) == 5


def test_square_footage_correction_is_logged_and_preserves_numbered_unit(caplog):
    index = UnitIndex()
    index.reconcile("2026-12-10", [listing("B:id")])
    assert list(index.reconcile("2026-12-14", [listing("B:id", sqft=525)])) == ["B:id"]
    assert "conflicting sqft" in caplog.text


def test_do_not_silently_choose_a_price_for_duplicate_offers():
    with pytest.raises(ValueError, match="conflicting prices"):
        UnitIndex().reconcile("2026-12-14", [listing("B:a", 2700), listing("B:b", 2800)])
