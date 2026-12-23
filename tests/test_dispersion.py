import numpy as np
import pandas as pd
import pytest

from shotledger.dispersion import (MODES, aim_zone, centre_strike_mask,
                                   dispersion_history, dispersion_stats,
                                   improvement, rolling, select_mode)


def club_frame(club="7 Iron", dates=None, sides=None, carries=None, n=None):
    n = n or len(sides)
    dates = dates or ["2026-12-01"] * n
    carries = carries if carries is not None else [150.0] * n
    return pd.DataFrame({"club": [club] * n, "session_date": list(dates),
                         "carry_side_yd": list(sides), "carry_yd": list(carries),
                         "shot_id": [f"s{i}" for i in range(n)],
                         "report_id": ["rep-1"] * n})


def test_stats_middle_is_center_of_pattern():
    # 10 shots around +2 left bias; one big shank right
    sides = [-2, 1, 3, 0, 2, 4, -1, 2, 3, 25]
    stats = dispersion_stats(club_frame(sides=sides))
    row = stats.iloc[0]
    # robust middle excludes the 25 shank -> mean of remaining ~ +1.4
    assert row["middle_side_robust"] == pytest.approx(1.4, abs=0.15)
    assert row["middle_side"] == pytest.approx(np.mean(sides), abs=0.01)


def test_stats_sigmas_raw_and_robust():
    sides = [-2, 1, 3, 0, 2, 4, -1, 2, 3, 25]
    carries = [150] * 9 + [90]  # the shank is also short
    stats = dispersion_stats(club_frame(sides=sides, carries=carries))
    row = stats.iloc[0]
    assert row["lr_sigma"] == pytest.approx(pd.Series(sides).std(), abs=0.01)
    assert row["fb_sigma"] == pytest.approx(pd.Series(carries).std(), abs=0.01)
    # robust sigmas ignore the single worst miss -> much tighter
    assert row["lr_sigma_robust"] < 2.5
    assert row["fb_sigma_robust"] < 2.0


def test_robust_keeps_at_least_eight_shots():
    sides = [0, 1, -1, 2, -2, 3, -3, 4, 40, 45]
    stats = dispersion_stats(club_frame(sides=sides))
    row = stats.iloc[0]
    # 10 shots: trim 10% -> 1 excluded by |side|; but with two huge misses the
    # floor of 8 retained shots applies -> excludes only the worst 2? floor keeps >= 8
    assert row["shots_used_robust"] >= 8


def test_normalized_sigma_pct_of_carry():
    sides = [3, -3, 3, -3, 3, -3, 3, -3, 3, -3]
    carries = [100.0] * 10
    stats = dispersion_stats(club_frame(club="PW", sides=sides, carries=carries))
    row = stats.iloc[0]
    expected = pd.Series(sides).std() / 100.0 * 100
    assert row["lr_sigma_pct"] == pytest.approx(expected, abs=0.05)


def test_typical_window_is_middle_plus_minus_sigma():
    sides = [3, -3, 2, -2, 1, -1, 4, -4, 0, 0]
    stats = dispersion_stats(club_frame(sides=sides))
    row = stats.iloc[0]
    assert row["window_lo"] == pytest.approx(row["middle_side"] - row["lr_sigma"], abs=0.01)
    assert row["window_hi"] == pytest.approx(row["middle_side"] + row["lr_sigma"], abs=0.01)


def test_history_one_row_per_club_session_with_robust_and_pct():
    f1 = club_frame(sides=[2, -2, 1, -1, 0, 0, 3, -3, 1, -1], dates=["2026-11-01"] * 10)
    f2 = club_frame(sides=[6, -6, 4, -4, 5, -5, 7, -7, 5, -5], dates=["2026-12-01"] * 10)
    hist = dispersion_history(pd.concat([f1, f2]))
    assert len(hist) == 2
    early = hist[hist["session_date"] == "2026-11-01"].iloc[0]
    late = hist[hist["session_date"] == "2026-12-01"].iloc[0]
    assert early["lr_sigma"] < late["lr_sigma"]  # got worse in this synthetic data


def test_improvement_summary_sorted_longest_first():
    """'Am I improving?' must list clubs longest-first like every other
    table: Driver before 7 Iron before Wedge, whatever the yardages say."""
    sides = [2, -2, 1, -1, 0, 0, 3, -3, 1, -1]
    frames = []
    for club, carry, dates in [("Wedge", 100.0, ["2026-11-01", "2026-12-01"]),
                               ("Driver", 250.0, ["2026-11-01", "2026-12-01"]),
                               ("7 Iron", 150.0, ["2026-11-01", "2026-12-01"])]:
        frames += [club_frame(club=club, sides=sides, carries=[carry] * 10,
                              dates=[d] * 10) for d in dates]
    summary = improvement(dispersion_history(pd.concat(frames)))
    assert list(summary["club"]) == ["Driver", "7 Iron", "Wedge"]


def test_dispersion_stats_sorted_longest_first():
    frames = [club_frame(club=c, carries=[y] * 10,
                         sides=[2, -2, 1, -1, 0, 0, 3, -3, 1, -1])
              for c, y in [("Driver", 250.0), ("50 Wedge", 100.0),
                           ("9 Iron", 130.0), ("4 Iron", 180.0),
                           ("Putter", 20.0)]]
    stats = dispersion_stats(pd.concat(frames, ignore_index=True))
    assert list(stats["club"]) == ["Driver", "4 Iron", "9 Iron", "50 Wedge",
                                   "Putter"]


def test_improvement_summary_empty_history():
    assert improvement(pd.DataFrame()).empty


def test_rolling_center_distance_and_pct():
    rng = np.random.default_rng(1)
    sides = rng.normal(0, 5, 50)
    carries = [150.0] * 50
    df = club_frame(sides=sides, carries=carries,
                    dates=["2026-12-01"] * 50)
    r = rolling(df, window=10)
    assert len(r) == 50
    # rolling spread in yards and as % of carry (first rows warm up to NaN)
    warm = r.dropna(subset=["spread_yd"])
    assert len(warm) > 40
    check = warm.assign(diff=(warm["spread_pct"] - warm["spread_yd"] / 150.0 * 100).abs())
    assert check["diff"].max() < 0.01


def test_worst_case_measures_from_the_aim_point_not_the_pin():
    """The docstring promises "how far a miss can finish from where you aimed".
    With a bias, that is radius_95 alone — adding |bias| measures from the pin."""
    sides = [8, 9, 7, 10, 6, 8, 9, 7, 8, 9]        # pattern sits 8 yd right
    carries = [150, 155, 145, 152, 148, 151, 149, 153, 147, 150]
    row = aim_zone(club_frame(sides=sides, carries=carries)).iloc[0]
    assert row["aim_side_yd"] == pytest.approx(8.2, abs=0.1)
    assert row["worst_case_from_aim_yd"] == pytest.approx(row["radius_95"], abs=0.05)
    # Kept as a separate number: worst finish measured from the TARGET LINE.
    assert row["worst_case_from_target_yd"] == pytest.approx(
        abs(row["aim_side_yd"]) + row["radius_95"], abs=0.05)


def landing_test_frame():
    return club_frame(sides=[3, -3, 2, -2, 1, -1, 4, -4, 0, 0],
                      carries=[150, 155, 145, 152, 148, 151, 149, 153, 147, 150])


def test_landing_ellipses_are_closed_loops():
    """The 68%/95% outlines must go all the way round, not just the top half."""
    from shotledger.figures import landing_overlay

    result = landing_overlay(landing_test_frame(), zones="both")
    loops = [t for t in result["figure"]["data"] if t.get('meta', {}).get('zone') in ('68', '95')]
    assert loops, "expected ellipse outlines"
    for t in loops:
        assert t["x"][0] == pytest.approx(t["x"][-1], abs=1e-6)
        assert t["y"][0] == pytest.approx(t["y"][-1], abs=1e-6)
        xs, ys = t["x"], t["y"]
        cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
        # A full loop is symmetric about its centre; a half-drawn arc (the old
        # 0..π sweep) is not.
        assert max(xs) - cx == pytest.approx(cx - min(xs), abs=0.01)
        # y is relative: the pin (and every ellipse centre) sits at 0
        assert cy == pytest.approx(0, abs=0.01)


def test_landing_centres_every_shape_on_one_point():
    """Ellipses, the X marker and the flag must agree on the pattern centre:
    the robust one the tables report, never the raw mean — on the shared
    green, at relative y = 0."""
    from shotledger.figures import landing_overlay
    from shotledger.dispersion import _club_stats

    frame = landing_test_frame()
    result = landing_overlay(frame, zones="both")
    fig = result["figure"]
    robust = _club_stats(frame)["middle_side_robust"]
    raw = _club_stats(frame)["middle_side"]
    assert raw != robust, "fixture needs raw and robust centres to differ"

    centres = []
    for t in fig["data"]:
        if t["name"].endswith("σ"):
            assert t["y"][0] == pytest.approx(0, abs=0.01)  # centred on the pin
            centres.append((max(t["x"]) + min(t["x"])) / 2)  # closed loop
        elif t["name"].endswith(("centre", "pin")):
            assert t["y"][0] == pytest.approx(0, abs=0.01)
            centres.append(t["x"][0])
    assert len(centres) >= 4
    for c in centres:
        assert c == pytest.approx(robust, abs=0.01)


def test_landing_traces_ship_relative_to_the_shots_average_carry():
    """y = carry − that club's avg carry, so the pattern rides the shared
    green wherever its club's club distances are."""
    from shotledger.figures import landing_overlay

    frame = landing_test_frame()
    fig = landing_overlay(frame)["figure"]
    dots = next(t for t in fig["data"] if t["name"] == "7 Iron")
    avg = float(frame["carry_yd"].mean())
    for carry, y in zip(frame["carry_yd"], dots["y"]):
        assert y == pytest.approx(carry - avg, abs=0.01)


def test_landing_draws_the_aim_window_box():
    """The window is a trace (not a layout shape) so club selection can hide
    it; it must contain the pattern it describes."""
    from shotledger.figures import landing_overlay

    fig = landing_overlay(landing_test_frame())["figure"]
    sides = [3, -3, 2, -2, 1, -1, 4, -4, 0, 0]
    wins = [t for t in fig["data"] if t["name"] == "7 Iron window"]
    assert wins, "expected the aim window rectangle"
    box = wins[0]
    assert box["x"][0] == pytest.approx(min(sides))
    assert box["x"][2] == pytest.approx(max(sides))
    dots = next(t for t in fig["data"] if t["name"] == "7 Iron")
    assert box["y"][0] <= min(dots["y"]) + 0.01
    assert box["y"][2] >= max(dots["y"]) - 0.01


def test_landing_ships_every_club_hidden_but_the_default():
    """One club at a time: the figure draws the default (longest) club and
    every other club's traces ride along hidden, one chip-click away; the
    axes are fixed once so selecting never re-scales the map."""
    from shotledger.figures import landing_overlay

    frames = [club_frame(club="Driver", sides=[2, -2, 1, -1, 0, 3, -3, 1, -1, 0],
                         carries=[250, 255, 245, 252, 248, 253, 247, 251, 249, 250]),
              club_frame(club="7 Iron", sides=[3, -3, 2, -2, 1, -1, 4, -4, 0, 0],
                         carries=[150, 155, 145, 152, 148, 151, 149, 153, 147, 150])]
    shots = pd.concat(frames, ignore_index=True)
    result = landing_overlay(shots)
    fig = result["figure"]
    assert result["clubs"] == ["Driver", "7 Iron"]
    assert result["default"] == "Driver"
    groups = {t["legendgroup"] for t in fig["data"]}
    assert groups == {"Driver", "7 Iron"}
    by_name = {t["name"]: t for t in fig["data"]}
    assert by_name["Driver"]["showlegend"] and by_name["7 Iron"]["showlegend"]
    assert set(by_name) >= {"Driver 1σ", "7 Iron 2σ"}
    # the other club's whole group ships hidden (shots too, not just zones)
    assert all(t.get("visible", True) == "legendonly"
               for t in fig["data"] if t["legendgroup"] == "7 Iron")
    # 95% set ships hidden in the legend, 68% visible (zones default)
    assert all(t.get("visible", True) == "legendonly"
               for t in fig["data"]
               if t["name"].endswith("2σ") and t["legendgroup"] == "Driver")
    assert all(t.get("visible", True) is True
               for t in fig["data"]
               if t["name"].endswith("1σ") and t["legendgroup"] == "Driver")
    x0, x1 = fig["layout"]["xaxis"]["range"]
    y0, y1 = fig["layout"]["yaxis"]["range"]
    assert x0 <= shots["carry_side_yd"].min() and x1 >= shots["carry_side_yd"].max()
    # the window follows the LONGEST club (the widest relative pattern) and
    # stays fixed for every club — selecting never re-scales the map
    from shotledger.figures import GREEN_DEPTH_YD, GREEN_FRINGE_YD
    for club in ("Driver", "7 Iron"):
        g = shots[shots["club"] == club]
        rel = g["carry_yd"] - float(g["carry_yd"].mean())
        assert y0 <= rel.min() and y1 >= rel.max()
    assert y0 <= -GREEN_DEPTH_YD / 2 - GREEN_FRINGE_YD
    assert y1 >= GREEN_DEPTH_YD / 2 + GREEN_FRINGE_YD
    # dots click through to the shot card: customdata starts shot_id, report_id
    driver = by_name["Driver"]
    assert driver["customdata"][0][0] and driver["customdata"][0][1]


def test_landing_window_zooms_to_the_green():
    """The window is sized to the GREEN plus a margin, not to every club's
    worst σ extent: framed on the ellipses, a 25×28-yd green shrinks to a
    postage stamp. The longest club's shots and the whole green stay inside;
    ellipses may bleed past the edges."""
    from shotledger.figures import (GREEN_DEPTH_YD, GREEN_FRINGE_YD,
                                    GREEN_VIEW_MARGIN_YD, GREEN_WIDTH_YD,
                                    landing_overlay)

    frames = [club_frame(club="Driver", sides=[2, -2, 1, -1, 0, 3, -3, 1, -1, 0],
                         carries=[250, 255, 245, 252, 248, 253, 247, 251, 249, 250]),
              club_frame(club="7 Iron", sides=[3, -3, 2, -2, 1, -1, 4, -4, 0, 0],
                         carries=[150, 155, 145, 152, 148, 151, 149, 153, 147, 150])]
    shots = pd.concat(frames, ignore_index=True)
    x0, x1 = landing_overlay(shots)["figure"]["layout"]["xaxis"]["range"]
    y0, y1 = landing_overlay(shots)["figure"]["layout"]["yaxis"]["range"]
    span_x, span_y = x1 - x0, y1 - y0
    # the green dominates the canvas instead of drowning in it
    assert span_x < 2 * GREEN_WIDTH_YD and span_y < 2 * GREEN_DEPTH_YD * 1.5
    # never smaller than the green plus its fringe and the margin
    assert span_x >= GREEN_WIDTH_YD + 2 * GREEN_FRINGE_YD + 2 * GREEN_VIEW_MARGIN_YD
    assert span_y >= GREEN_DEPTH_YD + 2 * GREEN_FRINGE_YD + 2 * GREEN_VIEW_MARGIN_YD
    # the longest club's shots stay fully inside the window
    g = shots[shots["club"] == "Driver"]
    rel = g["carry_yd"] - float(g["carry_yd"].mean())
    assert y0 <= rel.min() and y1 >= rel.max()


def test_landing_draws_one_sample_hole():
    """ONE USGA-average green with a fringe ring sits at the map's centre
    (relative y = 0), shared by every club — per-club greens were unreadable."""
    from shotledger.figures import (GREEN_DEPTH_YD, GREEN_FRINGE_YD,
                                    GREEN_WIDTH_YD, landing_overlay)

    frames = [club_frame(club="Driver", carries=[250.0 + i for i in range(10)],
                         sides=[1.0 + 0.1 * i for i in range(10)]),
              club_frame(club="7 Iron", carries=[150.0 + i for i in range(10)],
                         sides=[2.0 + 0.1 * i for i in range(10)])]
    result = landing_overlay(pd.concat(frames, ignore_index=True))
    fig = result["figure"]
    ell = [s for s in fig["layout"]["shapes"] if s.get("type") == "ellipse"]
    assert len(ell) == 2  # fringe ring + putting surface, ONE each
    fringe, surface = ell[0], ell[1]  # surface drawn last (on top)
    assert surface["x1"] - surface["x0"] == pytest.approx(GREEN_WIDTH_YD)
    assert surface["y1"] - surface["y0"] == pytest.approx(GREEN_DEPTH_YD)
    assert (surface["x0"] + surface["x1"]) / 2 == pytest.approx(0)
    assert (surface["y0"] + surface["y1"]) / 2 == pytest.approx(0)
    # fringe extends the surface by the fringe width on every side
    assert fringe["x1"] - surface["x1"] == pytest.approx(GREEN_FRINGE_YD)
    # every club's pin rides the green centre, at relative y = 0
    flags = [t for t in fig["data"]
             if (t.get("marker") or {}).get("symbol") == "flag"]
    assert len(flags) == 2  # one per club, but only one visible at a time
    for f in flags:
        assert f["y"][0] == pytest.approx(0)


def test_landing_rejects_unknown_zones():
    from shotledger.figures import landing_overlay

    with pytest.raises(ValueError):
        landing_overlay(landing_test_frame(), zones="everything")


def test_aim_zone_circle_radius_uses_wider_axis():
    sides = [3, -3, 2, -2, 1, -1, 4, -4, 0, 0]
    carries = [150, 155, 145, 152, 148, 151, 149, 153, 147, 150]
    zone = aim_zone(club_frame(sides=sides, carries=carries))
    row = zone.iloc[0]
    lr = pd.Series(sides).std()
    fb = pd.Series(carries).std()
    assert row["radius_95"] == pytest.approx(2 * max(lr, fb), abs=0.05)
    assert row["radius_68"] == pytest.approx(max(lr, fb), abs=0.05)
    assert row["aim_side_yd"] == pytest.approx(np.mean(sides), abs=0.01)


def test_aim_zone_one_row_per_club_sorted_longest_first():
    f7 = club_frame(club="7 Iron", sides=[1] * 10, carries=[150.0] * 10)
    fw = club_frame(club="PW", sides=[-1] * 10, carries=[110.0] * 10)
    zone = aim_zone(pd.concat([fw, f7]))
    assert list(zone["club"]) == ["7 Iron", "PW"]


def test_aim_zone_robust_center_and_worst_case():
    # one huge shank should not move the robust aim point much
    sides = [2, 1, 3, 0, 2, 4, -1, 2, 3, 30]
    zone = aim_zone(club_frame(sides=sides))
    row = zone.iloc[0]
    assert row["aim_side_robust_yd"] == pytest.approx(16 / 9, abs=0.05)
    assert row["aim_side_yd"] == pytest.approx(np.mean(sides), abs=0.01)
    # worst case measured from the AIM POINT is the 2σ radius; the extra
    # |bias| belongs to worst_case_from_target_yd, not this one
    assert row["worst_case_from_aim_yd"] == pytest.approx(row["radius_95"], abs=0.05)
    assert row["worst_case_from_target_yd"] == pytest.approx(
        abs(row["aim_side_yd"]) + row["radius_95"], abs=0.05)


def test_robust_mask_excludes_nothing_below_ten_shots():
    """Documents a sharp edge in the 'robust' statistics.

    The rule is "drop the worst 10%, but never go below _MIN_ROBUST_SHOTS(8)".
    Those two clauses only both allow an exclusion from n=10 up, so for any
    club with 9 or fewer shots the robust sigma is *identical* to the raw one.
    On real session data that is most club+session rows, which matters because
    improvement() builds its verdicts on lr_sigma_robust.
    """
    import numpy as np

    from shotledger.dispersion import _robust_mask

    for n in range(4, 10):
        values = np.arange(n, dtype=float)
        assert _robust_mask(values, float(np.median(values))).all(), n
    ten = np.arange(10, dtype=float)
    assert (~_robust_mask(ten, float(np.median(ten)))).sum() == 1


def test_observed_delta_from_zero_reports_contributing_dates_and_shots():
    dates = ['2026-11-01'] * 2 + ['2026-11-02'] * 3
    history = dispersion_history(club_frame(dates=dates, sides=[0, 0, -2, 2, None]))
    row = improvement(history).iloc[0]
    assert row['lr_change_yd'] == pytest.approx(2.83)
    assert (row['early_dates'], row['late_dates']) == (1, 1)
    assert (row['early_shots'], row['late_shots']) == (2, 3)
    single = improvement(history.iloc[:1]).iloc[0]
    assert pd.isna(single['lr_change_yd']) and single['late_dates'] == 0


def test_sparse_dispersion_keeps_valid_axes_and_leaves_spread_undefined():
    shots = club_frame(sides=[np.inf, 0, None], carries=[100, None, 120])
    row = dispersion_stats(shots).iloc[0]
    assert row['avg_carry_yd'] == 110 and row['middle_side'] == 0
    assert row['shots'] == 3 and (row['side_shots'], row['carry_shots']) == (1, 2)
    assert pd.isna(row['lr_sigma']) and pd.isna(row['window_lo'])
    zone = aim_zone(shots).iloc[0]
    assert zone['semi_y_68'] == pytest.approx(14.14)
    assert pd.isna(zone['semi_x_68']) and pd.isna(zone['radius_95'])


def test_rolling_spread_uses_only_complete_pairs():
    shots = club_frame(sides=[0, 1, -1, np.inf, 0, 2, None],
                       carries=[100, 110, 105, 999, 102, 103, 888])
    paired = shots.iloc[[0, 1, 2, 4, 5]]
    assert rolling(shots)['spread_yd'].dropna().tolist() == rolling(paired)['spread_yd'].dropna().tolist()


def test_old_object_columns_accept_missing_markers_and_numeric_strings():
    shots = club_frame(sides=[0, pd.NA, '2', 'missing'], carries=['100', None, 120, 140])
    assert dispersion_stats(shots).iloc[0]['middle_side'] == 1
    assert aim_zone(shots).iloc[0]['avg_carry_yd'] == 120
    assert len(rolling(shots)) == 4


def test_missing_summary_delta_is_null_next_to_an_observed_delta():
    shots = pd.concat([club_frame(club='PW', sides=[1]),
                       club_frame(sides=[1, 2, 3, 4], dates=['a', 'a', 'b', 'b'])])
    rows = improvement(dispersion_history(shots)).to_dict('records')
    assert rows[0]['lr_change_yd'] == 0 and rows[1]['lr_change_yd'] is None


# ---------------------------------------------------------------------------
# Shared strike toggle (All shots / Centre strikes)
# ---------------------------------------------------------------------------

def test_mode_constants_match_the_shared_gapping_definition():
    """The toggle is one definition, not three: dispersion borrows the 16 mm
    radial centre-strike rule and the ('centre', 'all') modes from gapping."""
    from shotledger import gapping, impact

    assert MODES == gapping.MODES == impact.MODES == ("centre", "all")
    from shotledger.gapping import CENTRE_RADIUS_MM
    from shotledger.figures import landing_overlay

    assert CENTRE_RADIUS_MM == 16
    assert landing_overlay(pd.DataFrame(), mode="centre")["centre_radius_mm"] == 16


def strike_frame():
    """Ten shots: impacts at 10, 16 (inclusive), 16.1 and 30 mm radially,
    plus missing and non-numeric pairs — none of those is a centre strike."""
    sides = [1, 2, -1, 0, 3, -2, 1, 0, 2, -3]
    carries = [150, 152, 148, 151, 149, 153, 147, 155, 150, 149]
    impacts = [(0.010, 0.0), (0.0, 0.016), (0.010, 0.010), (0.0, 0.030),
               (None, 0.01), ("x", 0.0)] + [(0.005, 0.0)] * 4
    df = club_frame(sides=sides, carries=carries)
    df["impact_offset"] = [o for o, _ in impacts]
    df["impact_height"] = [h for _, h in impacts]
    return df


def test_centre_strike_mask_is_inclusive_radial_and_pair_safe():
    mask = centre_strike_mask(strike_frame())
    # 10 mm, 16 mm (inclusive) and the 14.1 mm corner stay in; the 30 mm
    # miss, the missing and the non-numeric pairs stay out
    assert mask.tolist() == [True, True, True, False, False, False,
                             True, True, True, True]
    assert list(mask.index) == list(strike_frame().index)


def test_select_mode_filters_rows_and_rejects_unknown_modes():
    shots = strike_frame()
    assert select_mode(shots, "all") is shots
    kept = select_mode(shots, "centre")
    assert len(kept) == int(centre_strike_mask(shots).sum()) == 7
    assert (kept["impact_height"].astype(float) <= 0.016).all()
    with pytest.raises(ValueError):
        select_mode(shots, "recent")
    assert select_mode(pd.DataFrame(), "centre").empty


def landing_mode_frame():
    """Two clubs; half the shots of each are centre strikes pushed 8 yd
    right, half are off-centre strikes near the target.  Carries alternate
    ±2 yd so a repinned pattern has visible spread."""
    frames = []
    for club, base in (("Driver", 250.0), ("7 Iron", 150.0)):
        n = 12
        df = club_frame(club=club, n=n,
                        sides=[8 if i % 2 else -1 for i in range(n)],
                        carries=[base + (8 if i % 2 else 0) + (2 if i % 4 == 1 else -2)
                                 for i in range(n)])
        df["impact_offset"] = [0.008 if i % 2 else 0.030 for i in range(n)]
        df["impact_height"] = [0.0 if i % 2 else -0.020 for i in range(n)]
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def test_landing_overlay_centre_mode_filters_and_repins():
    from shotledger.figures import landing_overlay

    shots = landing_mode_frame()
    result = landing_overlay(shots, mode="centre")
    assert result["mode"] == "centre"
    dots = next(t for t in result["figure"]["data"]
                if t["name"] == "Driver" and t.get("customdata"))
    assert len(dots["x"]) == 6  # only the centre strikes of each club
    # the map re-pins to the centre strikes: their shifted pattern rides 0
    seven = shots[shots["club"] == "Driver"]
    centre = seven[centre_strike_mask(seven)]
    expected = sorted(round(float(c) - float(centre["carry_yd"].mean()), 2)
                      for c in centre["carry_yd"])
    assert sorted(dots["y"]) == expected
    assert min(expected) < 0 < max(expected)


def test_landing_overlay_centre_mode_ships_hidden_all_shot_context():
    from shotledger.figures import landing_overlay

    shots = landing_mode_frame()
    result = landing_overlay(shots, mode="centre", context_shots=shots)
    context = [t for t in result["figure"]["data"]
               if (t["name"] or "").endswith("all shots")]
    assert context, "centre mode with context must ship the faint all-shot set"
    assert all(t["visible"] is False for t in context)
    # every context trace rides its club's legendgroup, so chip selection
    # reveals/hides it with the pattern (the JS keys on the name suffix)
    for t in context:
        assert t["legendgroup"] in ("Driver", "7 Iron")
    scatter = [t for t in context if t["mode"] == "markers" and len(t["x"]) > 1]
    assert sum(len(t["x"]) for t in scatter) == 24  # all 12+12 paired shots
    # the all-shots marker sits at the all-shot median, shifted onto the pin
    markers = [t for t in context if len(t["x"]) == 1]
    assert len(markers) == 2
    for marker in markers:
        seven = shots[shots["club"] == marker["legendgroup"]]
        centre = seven[centre_strike_mask(seven)]
        assert marker["y"][0] == pytest.approx(
            float(seven["carry_yd"].median()) - float(centre["carry_yd"].mean()),
            abs=0.02)


def test_landing_overlay_all_mode_has_no_context_and_rejects_bad_modes():
    from shotledger.figures import landing_overlay

    shots = landing_mode_frame()
    result = landing_overlay(shots, context_shots=shots)  # default mode=all
    assert result["mode"] == "all"
    assert not [t for t in result["figure"]["data"]
                if (t["name"] or "").endswith("all shots")]
    with pytest.raises(ValueError):
        landing_overlay(shots, mode="misses")


def test_strike_comparison_overlays_both_patterns_for_one_club():
    from shotledger.figures import strike_comparison

    shots = landing_mode_frame()
    result = strike_comparison(shots, "7 Iron")
    summary = result["summary"]
    seven = shots[shots["club"] == "7 Iron"]
    centre = seven[centre_strike_mask(seven)]
    assert summary["all_shots"] == 12 and summary["centre_shots"] == 6
    assert summary["all_median_carry_yd"] == pytest.approx(
        float(seven["carry_yd"].median()), abs=0.06)
    assert summary["centre_median_carry_yd"] == pytest.approx(
        float(centre["carry_yd"].median()), abs=0.06)
    assert summary["median_carry_diff_yd"] == pytest.approx(
        summary["centre_median_carry_yd"] - summary["all_median_carry_yd"], abs=0.12)
    names = [t["name"] for t in result["figure"]["data"]]
    assert "All shots" in names and "Centre strikes" in names
    all_trace = next(t for t in result["figure"]["data"] if t["name"] == "All shots")
    assert len(all_trace["x"]) == 12
    # dots click through to the shot card
    assert all_trace["customdata"][0][0] and all_trace["customdata"][0][1]
    # a club nobody hit compares nothing
    assert strike_comparison(shots, "Putter") is None
    import json
    json.dumps(result, allow_nan=False)
