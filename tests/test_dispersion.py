import numpy as np
import pandas as pd
import pytest

from shotledger.dispersion import (GLOSSARY, aim_zone, dispersion_history,
                                   dispersion_stats, improvement, rolling)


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


def test_improvement_summary_sorted_longest_club_first():
    """'Am I improving?' must list clubs like every other table (longest
    first), not alphabetically: Driver before 7 Iron before Wedge."""
    sides = [2, -2, 1, -1, 0, 0, 3, -3, 1, -1]
    frames = []
    for club, carry, dates in [("Wedge", 100.0, ["2026-11-01", "2026-12-01"]),
                               ("Driver", 250.0, ["2026-11-01", "2026-12-01"]),
                               ("7 Iron", 150.0, ["2026-11-01", "2026-12-01"])]:
        frames += [club_frame(club=club, sides=sides, carries=[carry] * 10,
                              dates=[d] * 10) for d in dates]
    summary = improvement(dispersion_history(pd.concat(frames)))
    assert list(summary["club"]) == ["Driver", "7 Iron", "Wedge"]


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
    loops = [t for t in result["figure"]["data"] if t["name"].endswith(("68%", "95%"))]
    assert loops, "expected ellipse outlines"
    for t in loops:
        assert t["x"][0] == pytest.approx(t["x"][-1], abs=1e-6)
        assert t["y"][0] == pytest.approx(t["y"][-1], abs=1e-6)
        xs, ys = t["x"], t["y"]
        cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
        # A full loop is symmetric about its centre; a half-drawn arc (the old
        # 0..π sweep) is not.
        assert max(xs) - cx == pytest.approx(cx - min(xs), abs=0.01)
        assert max(ys) - cy == pytest.approx(cy - min(ys), abs=0.01)


def test_landing_centres_every_shape_on_one_point():
    """Ellipses and the X marker must agree on the pattern centre: the robust
    one the tables report, never the raw mean."""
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
        if t["name"].endswith(("68%", "95%")):
            centres.append((max(t["x"]) + min(t["x"])) / 2)  # closed loop
        elif t["name"].endswith("centre"):
            centres.append(t["x"][0])
    assert len(centres) >= 3
    for c in centres:
        assert c == pytest.approx(robust, abs=0.01)


def test_landing_draws_the_aim_window_box():
    from shotledger.figures import landing_overlay

    fig = landing_overlay(landing_test_frame())["figure"]
    rects = [s for s in fig["layout"]["shapes"] if s.get("type") == "rect"]
    assert rects, "expected the aim window rectangle"
    sides = [3, -3, 2, -2, 1, -1, 4, -4, 0, 0]
    # the aim window rectangle must contain the pattern it describes (raw carry
    # extremes) even though everything is lifted onto the sample green
    win = [s for s in fig["layout"]["shapes"] if s.get("type") == "rect"
           and abs(s["x0"] - min(sides)) < 0.01]
    assert win, "expected the aim window rectangle"
    box = win[0]
    assert box["x0"] == pytest.approx(min(sides))
    assert box["x1"] == pytest.approx(max(sides))
    dots = next(t for t in fig["data"] if t["name"] == "7 Iron")
    assert box["y0"] <= min(dots["y"]) + 0.01
    assert box["y1"] >= max(dots["y"]) - 0.01


def test_landing_groups_clubs_and_fixes_axes_for_toggling():
    """One map, every club a legendgroup (shots named by club, zones
    '<club> 68%'), axes framing ALL clubs whether shown or hidden so a
    toggle never re-scales the comparison."""
    from shotledger.figures import landing_overlay

    frames = [club_frame(club="Driver", sides=[2, -2, 1, -1, 0, 3, -3, 1, -1, 0],
                         carries=[250, 255, 245, 252, 248, 253, 247, 251, 249, 250]),
              club_frame(club="7 Iron", sides=[3, -3, 2, -2, 1, -1, 4, -4, 0, 0],
                         carries=[150, 155, 145, 152, 148, 151, 149, 153, 147, 150])]
    shots = pd.concat(frames, ignore_index=True)
    result = landing_overlay(shots)
    fig = result["figure"]
    assert result["clubs"] == ["Driver", "7 Iron"]
    groups = {t["legendgroup"] for t in fig["data"]}
    assert groups == {"Driver", "7 Iron"}
    by_name = {t["name"]: t for t in fig["data"]}
    assert by_name["Driver"]["showlegend"] and by_name["7 Iron"]["showlegend"]
    assert set(by_name) >= {"Driver 68%", "7 Iron 95%"}
    # 95% set ships hidden in the legend, 68% visible (zones default)
    assert all(t.get("visible", True) == "legendonly"
               for t in fig["data"] if t["name"].endswith("95%"))
    assert all(t.get("visible", True) is True
               for t in fig["data"] if t["name"].endswith("68%"))
    x0, x1 = fig["layout"]["xaxis"]["range"]
    y0, y1 = fig["layout"]["yaxis"]["range"]
    assert x0 <= shots["carry_side_yd"].min() and x1 >= shots["carry_side_yd"].max()
    # the pattern is lifted onto its sample green (green centre = the club's
    # avg carry), so the y axis must frame every green and every 95% extent
    from shotledger.figures import GREEN_DEPTH_YD, GREEN_FRINGE_YD
    for club in ("Driver", "7 Iron"):
        avg = float(shots[shots["club"] == club]["carry_yd"].mean())
        assert y0 <= avg - GREEN_DEPTH_YD / 2 - GREEN_FRINGE_YD
        assert y1 >= avg + GREEN_DEPTH_YD / 2 + GREEN_FRINGE_YD
    assert y0 < 200 < 245  # both clubs' greens framed, not just one
    # dots click through to the shot card: customdata starts shot_id, report_id
    driver = by_name["Driver"]
    assert driver["customdata"][0][0] and driver["customdata"][0][1]


def test_landing_draws_sample_hole():
    """Every club gets a USGA-average green centred on its own pattern, a
    fringe ring, and a flag at the pin; the y axis frames the greens."""
    from shotledger.figures import (GREEN_DEPTH_YD, GREEN_FRINGE_YD,
                                    GREEN_WIDTH_YD, landing_overlay)

    result = landing_overlay(landing_test_frame())
    fig = result["figure"]
    ell = [s for s in fig["layout"]["shapes"] if s.get("type") == "ellipse"]
    assert len(ell) == 2  # fringe ring + putting surface
    fringe, surface = ell[0], ell[1]  # surface drawn last (on top)
    assert surface["x1"] - surface["x0"] == pytest.approx(GREEN_WIDTH_YD)
    assert surface["y1"] - surface["y0"] == pytest.approx(GREEN_DEPTH_YD)
    # fringe extends the surface by the fringe width on every side
    assert fringe["x1"] - surface["x1"] == pytest.approx(GREEN_FRINGE_YD)
    flags = [t for t in fig["data"]
             if (t.get("marker") or {}).get("symbol") == "flag"]
    assert len(flags) == 1
    # the pin sits at the club's centre of pattern, on the green centre line
    assert flags[0]["x"][0] == pytest.approx(surface["x0"] + GREEN_WIDTH_YD / 2)
    assert flags[0]["y"][0] == pytest.approx(surface["y0"] + GREEN_DEPTH_YD / 2)


def test_landing_rejects_unknown_zones():
    from shotledger.figures import landing_overlay

    with pytest.raises(ValueError):
        landing_overlay(landing_test_frame(), zones="everything")


def test_glossary_covers_key_terms():
    terms = " ".join(t.lower() for t, _ in GLOSSARY)
    for key in ("sigma", "robust", "middle", "carry", "1σ".lower()):
        assert key in terms
    assert all(len(d.split()) > 5 for _, d in GLOSSARY)  # real definitions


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
