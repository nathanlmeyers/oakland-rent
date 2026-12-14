from scraper.geo import CORE_NEIGHBORHOODS, NEIGHBORHOOD_ORDER, NEIGHBORHOODS, SEARCH_BBOXES, assign_neighborhood


def test_known_buildings():
    assert assign_neighborhood(37.80644, -122.26964) == "Downtown"      # 447 17th St
    assert assign_neighborhood(37.8131, -122.26285) == "Uptown"         # 312 24th St
    assert assign_neighborhood(37.79543, -122.273186) == "Jack London"  # 335 3rd St
    assert assign_neighborhood(37.804405, -122.26196) == "Lake Merritt" # 1800 Madison
    assert assign_neighborhood(37.803356, -122.274506) == "Downtown"    # 1150 Clay (12th & Clay)
    assert assign_neighborhood(37.80012, -122.27412) == "Old Oakland"   # 777 Broadway
    assert assign_neighborhood(37.801453, -122.26974) == "Chinatown"    # 1100 Webster


def test_added_areas():
    assert assign_neighborhood(37.81665, -122.28442) == "West Oakland"  # 2242 Magnolia
    assert assign_neighborhood(37.8049, -122.2951) == "West Oakland"    # West Oakland BART
    assert assign_neighborhood(37.8291, -122.2671) == "MacArthur"       # MacArthur BART
    assert assign_neighborhood(37.8215, -122.2640) == "MacArthur"       # Pill Hill, 32nd & Telegraph
    assert assign_neighborhood(37.8284, -122.2565) == "MacArthur"       # 4045 Broadway
    assert assign_neighborhood(37.8170, -122.2700) != "MacArthur"       # 28th St stays in the core


def test_outside_area_dropped():
    assert assign_neighborhood(37.79294, -122.25658) is None   # 825 6th Ave (east of lake)
    assert assign_neighborhood(37.8130, -122.2530) is None     # Adams Point
    assert assign_neighborhood(37.8400, -122.2900) is None     # Emeryville
    assert assign_neighborhood(None, None) is None


def test_every_neighborhood_is_ordered():
    assert sorted({n for n, *_ in NEIGHBORHOODS}) == sorted(NEIGHBORHOOD_ORDER)


def test_chinatown_vs_jack_london_split_along_freeway():
    assert assign_neighborhood(37.796375, -122.26473) == "Chinatown"   # 55 8th St
    assert assign_neighborhood(37.798584, -122.27062) == "Chinatown"   # 725 Harrison St
    assert assign_neighborhood(37.794144, -122.26894) == "Jack London" # 180 3rd St


def test_search_boxes_cover_every_neighborhood():
    for name, w, s, e, n in NEIGHBORHOODS:
        lng, lat = (w + e) / 2, (s + n) / 2
        assert any(b["west"] <= lng <= b["east"] and b["south"] <= lat <= b["north"] for b in SEARCH_BBOXES), name
    assert set(CORE_NEIGHBORHOODS) < set(NEIGHBORHOOD_ORDER)
