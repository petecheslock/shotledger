"""Longest-first sort key: every club name family lands driver-first."""

import pandas as pd

from shotledger.clubs import club_sort_key, sort_clubs, sort_values


def test_full_bag_order():
    bag = ["Putter", "Driver", "3 Wood", "7 Wood", "4 Hybrid", "U3",
           "3 Iron", "4 Iron", "7 Iron", "9 Iron", "PW", "Pitching Wedge",
           "50 Wedge", "Gap Wedge", "Sand Wedge", "56 Degrees",
           "60 Wedge", "Unknown"]
    assert sort_clubs(bag) == [
        "Driver", "3 Wood", "7 Wood", "U3", "4 Hybrid",
        "3 Iron", "4 Iron", "7 Iron", "9 Iron",
        "Pitching Wedge", "PW", "50 Wedge", "Gap Wedge",
        "Sand Wedge", "56 Degrees", "60 Wedge", "Putter", "Unknown"]


def test_irons_ascend_by_number():
    # the reported bug: numbered irons must never scatter with distance
    irons = ["5 Iron", "9 Iron", "4 Iron", "7 Iron", "6 Iron", "8 Iron"]
    assert sort_clubs(irons) == [f"{n} Iron" for n in (4, 5, 6, 7, 8, 9)]


def test_angle_wedges_ascend_by_loft():
    wedges = ["50 Wedge", "60", "54 Wedge", "56 Degrees", "52 Wedge"]
    # a bare "60" is unrecognized (not guessed as a 60-degree wedge)
    assert sort_clubs(wedges) == ["50 Wedge", "52 Wedge", "54 Wedge",
                                  "56 Degrees", "60"]


def test_wedge_aliases_between_angle_numbers():
    wedges = ["LW", "SW", "GW", "PW", "AW", "Wedge"]
    # nominal lofts 46, 50, 52, 53, 55, 59 — longest (lowest loft) first
    assert sort_clubs(wedges) == ["PW", "AW", "GW", "Wedge", "SW", "LW"]


def test_compact_and_messy_names_parse():
    # pretty_club splits "4Iron" -> "4 Iron"; raw/hyphenated spellings parse too
    assert club_sort_key("4Iron")[:2] == club_sort_key("4 Iron")[:2]
    assert club_sort_key("PitchingWedge")[:2] == club_sort_key("Pitching Wedge")[:2]
    assert sort_clubs(["4-Iron", "9 Iron", "4 Iron"]) == ["4 Iron", "4-Iron",
                                                          "9 Iron"]
    # hybrids out-drive same-numbered irons: they sort ahead of them
    assert sort_clubs(["Driver", "4H", "4 Iron"]) == ["Driver", "4H", "4 Iron"]
    # "W" means wood — TrackMan's 5-wood is "5W", not a wedge
    assert sort_clubs(["5W", "3W", "Driver", "7 Iron"]) == ["Driver", "3W",
                                                            "5W", "7 Iron"]


def test_unknowns_last_then_unknown_sentinel():
    names = ["Unknown", "Mystery Stick", "7 Iron", "Blasty Thing"]
    assert sort_clubs(names) == ["7 Iron", "Blasty Thing", "Mystery Stick",
                                 "Unknown"]


def test_ties_break_stably_by_name():
    # same family, no loft: alphabetical inside the bucket
    assert sort_clubs(["Practice W", "Range W"]) == ["Practice W", "Range W"]
    assert sort_clubs(["Baffy", "Driving Iron"]) == ["Baffy", "Driving Iron"]
    assert sort_clubs(["", None]) == ["", None]  # sorts, never raises


def test_sort_values_is_longest_first_and_stable_within_club():
    df = pd.DataFrame({"club": ["Driver", "7 Iron", "50 Wedge", "Driver"],
                       "n": [1, 2, 3, 4]})
    out = sort_values(df).reset_index(drop=True)
    assert list(out["club"]) == ["Driver", "Driver", "7 Iron", "50 Wedge"]
    assert list(out["n"]) == [1, 4, 2, 3]  # original order inside Driver


def test_sort_values_empty_and_keyless_frames_pass_through():
    assert sort_values(pd.DataFrame()).empty
    keyless = pd.DataFrame({"n": [2, 1]})
    assert list(sort_values(keyless)["n"]) == [2, 1]
