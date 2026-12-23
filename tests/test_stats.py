import pandas as pd
import pytest

from shotledger.stats import club_stats, club_history


def frames():
    # sides -10..+9.98 so the trimmed Middle 60 mean lands on -0.0
    sides = [x * 2.22 - 10.0 for x in range(10)]
    seven = [{"club": "7 Iron", "session_date": "2026-12-01",
              "carry_yd": float(c), "carry_side_yd": float(s)}
             for c, s in zip(range(148, 158), sides)]
    return pd.DataFrame(seven + [
        {"club": "PW", "session_date": "2026-12-01", "carry_yd": 110.0, "carry_side_yd": -3.0},
        {"club": "PW", "session_date": "2026-12-01", "carry_yd": 115.0, "carry_side_yd": 4.0},
    ])


def test_club_stats_core_numbers():
    stats = club_stats(frames())
    row = stats.set_index("club").loc["7 Iron"]
    assert row["shots"] == 10
    assert row["longest"] == pytest.approx(157.0)
    assert row["shortest"] == pytest.approx(148.0)
    assert row["avg"] == pytest.approx(152.5)
    assert row["middle"] == pytest.approx(152.5)
    # sides -10..+9.98 -> trimmed Middle 60 mean is -0.0 (slight left bias)
    assert row["avg_side"] == pytest.approx(-0.0, abs=1e-4)
    raw_side_stdev = pd.Series([x * 2.22 - 10 for x in range(10)]).std()
    assert row["side_stdev"] == pytest.approx(raw_side_stdev, abs=0.06)


def test_club_stats_typical_carry_excludes_outliers():
    stats = club_stats(frames())
    row = stats.set_index("club").loc["7 Iron"]
    # middle 60% of 148..157 = values 150..155 -> avg 152.5
    assert row["middle_60"] == pytest.approx(152.5)
    # the trimmed mean (robust bias) is -0.0 here
    assert row["avg_side"] == pytest.approx(-0.0, abs=1e-4)


def test_middle_60_small_sample_matches_mean_and_keeps_api_field():
    from shotledger.stats import MIDDLE_60_EXPLANATION, MIDDLE_60_LABEL

    row = club_stats(frames()).set_index("club").loc["PW"]
    assert row["middle_60"] == pytest.approx(112.5)
    assert MIDDLE_60_LABEL == "Typical carry (Middle 60)"
    assert "fewer than five" in MIDDLE_60_EXPLANATION


def test_club_stats_push_pull_split():
    stats = club_stats(frames())
    row = stats.set_index("club").loc["7 Iron"]
    sides = [x * 2.22 - 10.0 for x in range(10)]
    assert row["left"] == sum(1 for s in sides if s < 0)
    assert row["right"] == sum(1 for s in sides if s > 0)
    # PW: one left, one right
    pw = stats.set_index("club").loc["PW"]
    assert (pw["left"], pw["right"]) == (1, 1)


def test_club_stats_avg_side_cannot_trim_a_shank_below_five_shots():
    """Named for what actually happens: with 3 shots nothing is trimmed.

    k = floor(3 * 0.2) = 0, so the "trimmed" mean is the plain mean and a
    single shank dominates it. Trimming only begins to bite at 5+ shots —
    see `test_club_stats_avg_side_trims_a_shank_at_five_shots`.
    """
    df = frames()
    shanked = pd.concat([df, pd.DataFrame([
        {"club": "PW", "session_date": "2026-12-01", "carry_yd": 40.0,
         "carry_side_yd": -60.0}])])
    pw = club_stats(shanked).set_index("club").loc["PW"]
    assert pw["shots"] == 3
    assert pw["avg_side"] == pytest.approx(-19.7)  # plain mean of [-60,-3,4]


def test_club_stats_avg_side_trims_a_shank_at_five_shots():
    """The behaviour the old name promised, asserted where it is real."""
    rows = [{"club": "PW", "session_date": "2026-12-01", "carry_yd": 110.0,
             "carry_side_yd": s} for s in (-3.0, -1.0, 0.0, 4.0, -60.0)]
    pw = club_stats(pd.DataFrame(rows)).set_index("club").loc["PW"]
    assert pw["shots"] == 5
    # k = floor(5 * 0.2) = 1, so the -60 shank and the +4 are both trimmed
    assert pw["avg_side"] == pytest.approx(-1.3, abs=0.05)
    # and the untrimmed mean would have been far worse
    assert pw["avg_side"] > -5.0


def test_club_stats_sorted_longest_first():
    # driver-end first, whatever the yardages say
    stats = club_stats(frames())
    assert list(stats["club"]) == ["7 Iron", "PW"]


def test_club_history_one_row_per_club_per_session():
    df = frames()
    more = df.copy()
    more["session_date"] = "2026-11-01"
    df = pd.concat([df, more])
    hist = club_history(df)
    assert len(hist) == 4  # 2 clubs x 2 sessions
    pw = hist[(hist["club"] == "PW")].sort_values("session_date")
    assert list(pw["avg_carry"]) == [112.5, 112.5]
    assert list(pw["shots"]) == [2, 2]


def test_club_history_longest_first_chronological_within_club():
    df = frames()
    older = df.copy()
    older["session_date"] = "2026-11-01"
    hist = club_history(pd.concat([df, older]))
    assert list(hist["club"]) == ["7 Iron", "7 Iron", "PW", "PW"]
    seven = hist[hist["club"] == "7 Iron"]["session_date"].tolist()
    assert seven == sorted(seven)


def test_trimmed_mean_ignores_missing_values():
    """NaN must not shift the trim window.

    np.sort puts NaN last, so an unfiltered NaN makes the trim asymmetric:
    it eats a real low value while the NaN itself survives at the top end.
    """
    from shotledger.stats import _trimmed_mean

    clean = _trimmed_mean([1.0, 2.0, 3.0, 5.0], 0.2)
    with_nan = _trimmed_mean([1.0, 2.0, 3.0, float("nan"), 5.0], 0.2)
    assert with_nan == pytest.approx(clean)


def test_trimmed_mean_all_missing_is_nan():
    import math

    from shotledger.stats import _trimmed_mean

    assert math.isnan(_trimmed_mean([float("nan")] * 3, 0.2))


def test_distance_stats_keep_rows_but_only_use_finite_measurements():
    shots = pd.DataFrame({"club": ["PW"] * 2, "session_date": ["2026-12-01"] * 2,
                          "carry_yd": [110.0, float("inf")], "carry_side_yd": [4.0, None]})
    row = club_stats(shots).iloc[0]
    assert row.shots == 2 and row.avg == row.middle_60 == 110
    assert row.carry_shots == row.side_shots == 1
    hist = club_history(shots).iloc[0]
    assert hist.shots == 2 and hist.carry_shots == hist.side_shots == 1
    for sample in (shots, shots.iloc[:1]):
        assert pd.isna(club_stats(sample).iloc[0].side_stdev)
        assert pd.isna(club_history(sample).iloc[0].side_stdev)


def _carries(club, values):
    return pd.DataFrame([{"club": club, "session_date": "2026-12-01",
                          "carry_yd": float(v), "carry_side_yd": 0.0}
                         for v in values])


def test_club_stats_likely_band_uses_p80_p20_at_twenty_shots():
    stats = club_stats(_carries("7 Iron", list(range(140, 160))))
    row = stats.set_index("club").loc["7 Iron"]
    assert row["likely_source"] == "p20-p80"
    assert row["likely_long"] == pytest.approx(155.2)
    assert row["likely_short"] == pytest.approx(143.8)


def test_club_stats_likely_band_falls_back_to_median_iqr_below_twenty_shots():
    stats = club_stats(_carries("7 Iron", list(range(140, 152))))
    row = stats.set_index("club").loc["7 Iron"]
    assert row["likely_source"] == "iqr"
    # median 145.5, half-IQR 2.75 → band 142.8–148.2 at the shipped 1 dp.
    assert row["likely_long"] == pytest.approx(148.2)
    assert row["likely_short"] == pytest.approx(142.8)


def test_club_stats_likely_band_ignores_one_massive_outlier():
    clean = list(range(150, 165))
    with_shank = clean + [60.0]
    a = club_stats(_carries("7 Iron", clean)).set_index("club").loc["7 Iron"]
    b = club_stats(_carries("7 Iron", with_shank)).set_index("club").loc["7 Iron"]
    # A lone 90-yard shank barely moves the trimmed band ends...
    assert abs(b["likely_short"] - a["likely_short"]) < 2.0
    assert abs(b["likely_long"] - a["likely_long"]) < 2.0
    # ...but it would stretch the raw observed range by 90 yd.
    assert b["shortest"] == pytest.approx(60.0)


def test_club_stats_likely_band_needs_ten_measured_carries():
    row = club_stats(_carries("7 Iron", list(range(150, 159)))).set_index("club").loc["7 Iron"]
    assert row["carry_shots"] == 9
    assert pd.isna(row["likely_long"]) and pd.isna(row["likely_short"])
    assert row["likely_source"] == ""
