"""Area boundary and neighborhood assignment for the tracked part of Oakland.

Neighborhoods are axis-aligned boxes (west, south, east, north) checked in order; the first match
wins. Anything outside every box is outside the tracked area and is dropped by the scraper.
"""
from __future__ import annotations

# Zillow search boxes, one per region, each slightly larger than the neighborhoods it covers.
# Separate boxes keep Adams Point and Emeryville out of the results, which one big box would not.
SEARCH_BBOXES: list[dict[str, float]] = [
    {"west": -122.282, "south": 37.791, "east": -122.256, "north": 37.818},  # downtown core
    {"west": -122.306, "south": 37.796, "east": -122.279, "north": 37.8265},  # West Oakland
    {"west": -122.280, "south": 37.818, "east": -122.255, "north": 37.8335},  # 29th St to MacArthur BART
]

# (name, west, south, east, north). Order matters: more specific boxes first.
NEIGHBORHOODS: list[tuple[str, float, float, float, float]] = [
    # I-880 runs diagonally, so Jack London is two boxes: west of Broadway it reaches 8th St,
    # east of Broadway only to about 6th St.
    ("Jack London", -122.2820, 37.7910, -122.2680, 37.7983),
    ("Jack London", -122.2680, 37.7910, -122.2600, 37.7960),
    ("Old Oakland", -122.2795, 37.7983, -122.2717, 37.8027),
    ("Chinatown", -122.2717, 37.7960, -122.2600, 37.8027),
    ("Lake Merritt", -122.2650, 37.8027, -122.2560, 37.8090),
    ("Downtown", -122.2795, 37.8027, -122.2650, 37.8090),
    ("KONO", -122.2725, 37.8125, -122.2655, 37.8185),
    ("Uptown", -122.2795, 37.8090, -122.2600, 37.8185),
    # 29th St up to a few blocks past 40th St (Pill Hill, Mosswood and the blocks around MacArthur BART).
    ("MacArthur", -122.2795, 37.8185, -122.2555, 37.8330),  # east edge takes in Broadway at 40th
    # West of I-980, between I-880 (south and west) and I-580 (north).
    ("West Oakland", -122.3050, 37.7970, -122.2795, 37.8260),
]

# The headline "Downtown Oakland" median covers only these, so adding outlying areas does not move it.
CORE_NEIGHBORHOODS = ["Downtown", "Uptown", "KONO", "Lake Merritt", "Old Oakland", "Chinatown", "Jack London"]
NEIGHBORHOOD_ORDER = [*CORE_NEIGHBORHOODS, "MacArthur", "West Oakland"]


def assign_neighborhood(lat: float | None, lng: float | None) -> str | None:
    if lat is None or lng is None:
        return None
    for name, w, s, e, n in NEIGHBORHOODS:
        if w <= lng <= e and s <= lat <= n:
            return name
    return None
