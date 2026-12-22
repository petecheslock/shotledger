"""The aim window: the yard box your club actually covers, from real extremes.

Bounded by your own shortest / longest / most-left / most-right shots, so it is
a statement about your game, not about a normal-distribution assumption.
"""
import numpy as np
import pandas as pd
import pytest

from shotledger.dispersion import aim_window

SIDES = [-12.6, -8.0, -3.0, 0.0, 2.0, 5.0, 9.0, 11.0, 15.9, -12.0]
CARRIES = [146.4, 150.0, 152.0, 155.0, 157.0, 158.0, 160.0, 161.0, 163.9, 149.0]


@pytest.fixture
def shots():
    return pd.DataFrame({"club": ["7 Iron"] * 10,
                         "carry_yd": CARRIES,
                         "carry_side_yd": SIDES})


def test_window_edges_are_the_actual_extremes(shots):
    w = aim_window(shots).iloc[0]
    assert w["side_left_yd"] == pytest.approx(min(SIDES))
    assert w["side_right_yd"] == pytest.approx(max(SIDES))
    assert w["carry_short_yd"] == pytest.approx(min(CARRIES))
    assert w["carry_long_yd"] == pytest.approx(max(CARRIES))


def test_window_size_is_the_span_in_yards(shots):
    w = aim_window(shots).iloc[0]
    assert w["width_yd"] == pytest.approx(max(SIDES) - min(SIDES))
    assert w["depth_yd"] == pytest.approx(max(CARRIES) - min(CARRIES))


def test_aim_point_is_the_center_of_the_window(shots):
    w = aim_window(shots).iloc[0]
    assert w["aim_side_yd"] == pytest.approx((min(SIDES) + max(SIDES)) / 2)
    assert w["aim_carry_yd"] == pytest.approx((min(CARRIES) + max(CARRIES)) / 2)


def test_robust_window_drops_the_shank_but_keeps_the_rest():
    sides = SIDES + [-60.0]          # one shank way left
    carries = CARRIES + [40.0]       # same shot, topped
    df = pd.DataFrame({"club": ["7 Iron"] * 11, "carry_yd": carries,
                       "carry_side_yd": sides})
    w = aim_window(df).iloc[0]
    assert w["shots"] == 11
    assert w["shots_used_robust"] == 10
    assert w["robust_side_left_yd"] == pytest.approx(min(SIDES))
    assert w["robust_carry_short_yd"] == pytest.approx(min(CARRIES))
    # The shank must not be allowed to widen the window you'd play from.
    assert w["side_left_yd"] == pytest.approx(-60.0)
    assert w["width_yd"] > w["robust_width_yd"]


def test_small_samples_use_every_shot_for_robust_too():
    """With too few shots, trimming would invent a window you never hit."""
    df = pd.DataFrame({"club": ["Driver"] * 4, "carry_yd": [220, 230, 240, 180],
                       "carry_side_yd": [-5, 0, 5, -20]})
    w = aim_window(df).iloc[0]
    assert w["shots_used_robust"] == 4
    assert w["robust_side_left_yd"] == pytest.approx(-20.0)
    assert w["robust_width_yd"] == pytest.approx(w["width_yd"])


def test_one_shot_window_is_degenerate_but_defined():
    df = pd.DataFrame({"club": ["putter-ish"], "carry_yd": [12.0],
                       "carry_side_yd": [1.5]})
    w = aim_window(df).iloc[0]
    assert w["side_left_yd"] == w["side_right_yd"] == pytest.approx(1.5)
    assert w["width_yd"] == 0.0
    assert w["aim_carry_yd"] == pytest.approx(12.0)


def test_empty_input_returns_empty_frame():
    assert aim_window(pd.DataFrame()).empty


def test_window_keeps_independent_measurements_and_counts():
    frame = pd.DataFrame({'club': ['PW'] * 3, 'carry_yd': [110, 120, np.inf],
                          'carry_side_yd': [None, -np.inf, None]})
    row = aim_window(frame).iloc[0]
    assert row['shots'] == 3
    assert row['depth_yd'] == row['robust_depth_yd'] == 10
    assert pd.isna(row['width_yd']) and pd.isna(row['robust_aim_side_yd'])
    assert (row['side_shots'], row['carry_shots']) == (0, 2)


def test_one_row_per_club_sorted_longest_first():
    df = pd.DataFrame({
        "club": ["7 Iron"] * 3 + ["Driver"] * 3,
        "carry_yd": [150, 155, 160, 230, 240, 250],
        "carry_side_yd": [-5, 0, 5, -10, 0, 10]})
    out = aim_window(df)
    assert list(out["club"]) == ["Driver", "7 Iron"]


def test_scoped_window_shrinks_with_fewer_shots(shots):
    """Aim guidance must track the scope switch, not silently use all history."""
    full = aim_window(shots).iloc[0]["width_yd"]
    subset = aim_window(shots.iloc[:3]).iloc[0]["width_yd"]
    assert subset < full


def test_no_negative_width_when_all_shots_identical():
    df = pd.DataFrame({"club": ["Wedge"] * 3, "carry_yd": [100.0] * 3,
                       "carry_side_yd": [0.0] * 3})
    w = aim_window(df).iloc[0]
    assert w["width_yd"] == 0.0 and w["depth_yd"] == 0.0
