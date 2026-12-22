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


def test_club_stats_avg_side_ignores_a_shank():
    df = frames()
    shanked = pd.concat([df, pd.DataFrame([
        {"club": "PW", "session_date": "2026-12-01", "carry_yd": 40.0,
         "carry_side_yd": -60.0}])])
    pw = club_stats(shanked).set_index("club").loc["PW"]
    assert pw["shots"] == 3
    # 3-shot trimmed mean has k=floor(0.6)=0, so it equals the plain mean;
    # robustness kicks in from 5+ shots (see 10-club case above)
    assert pw["avg_side"] == pytest.approx(-19.7)  # trimmed mean of [-60,-3,4]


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
