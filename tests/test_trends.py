import json

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from shotledger.api import create_app
from shotledger.dispersion import rolling
from shotledger.figures import rolling_spread
from shotledger.store import Store
from shotledger.trends import (compare_periods, period_summary,
                               validate_disjoint_periods)


def shots(club="7 Iron", day="2026-01-01", n=5, carry=100.0, side=1.0,
          report=None, start=0):
    report = report or f"report-{day}-{club}"
    return pd.DataFrame({
        "club": [club] * n,
        "session_date": [day] * n,
        "shot_time": [f"10:{i:02d}" for i in range(start, start + n)],
        "report_id": [report] * n,
        "shot_id": [f"{report}-{i}" for i in range(start, start + n)],
        "carry_yd": [carry + i for i in range(n)],
        "carry_side_yd": [side + (i % 3 - 1) for i in range(n)],
    })


def test_period_validation_rejects_overlap_and_reversed_ranges():
    a, b = validate_disjoint_periods(
        ("2026-02-01", "2026-02-28"), ("2026-01-01", "2026-01-31"))
    assert a == ("2026-01-01", "2026-01-31")
    assert b == ("2026-02-01", "2026-02-28")
    with pytest.raises(ValueError, match="disjoint"):
        validate_disjoint_periods(("2026-01-01", "2026-01-31"),
                                  ("2026-01-31", "2026-02-01"))
    with pytest.raises(ValueError, match="reversed"):
        validate_disjoint_periods(("2026-02-01", "2026-01-01"),
                                  ("2026-03-01", "2026-03-02"))


def test_period_summary_counts_dates_not_reports_and_metric_finite_counts():
    first = shots(n=3, report="r1")
    second = shots(n=2, report="r2", start=3)
    frame = pd.concat([first, second], ignore_index=True)
    row = period_summary(frame).iloc[0]
    assert row["shots"] == 5
    assert row["practice_dates"] == 1
    assert row["reports"] == 2
    assert row["mean_carry_yd_n"] == 5

    missing = frame.copy()
    missing.loc[0, "carry_yd"] = None
    missing.loc[1, "carry_side_yd"] = float("inf")
    row = period_summary(missing).iloc[0]
    assert row["shots"] == 5
    assert row["mean_carry_yd_n"] == 4
    assert row["mean_side_yd_n"] == 4


def test_compare_periods_keeps_club_present_in_only_one_period_and_zero_delta():
    a = shots("7 Iron", "2026-01-01", n=5, carry=100)
    b = pd.concat([
        shots("7 Iron", "2026-02-01", n=5, carry=110),
        shots("PW", "2026-02-01", n=5, carry=80),
    ], ignore_index=True)
    rows = compare_periods(a, b).to_dict("records")
    iron = next(row for row in rows if row["club"] == "7 Iron")
    wedge = next(row for row in rows if row["club"] == "PW")
    assert iron["mean_carry_yd_change"] == pytest.approx(10)
    assert iron["a_shots"] == iron["b_shots"] == 5
    assert iron["a_practice_dates"] == iron["b_practice_dates"] == 1
    assert wedge["a_shots"] == wedge["a_practice_dates"] == 0
    assert wedge["b_shots"] == 5
    assert wedge["mean_carry_yd_change"] is None


def test_zero_mean_baseline_keeps_absolute_delta_without_percentage():
    a = shots(n=5, side=0, carry=100)
    a["carry_side_yd"] = 0.0
    b = shots(n=5, side=2, carry=100)
    b["carry_side_yd"] = 2.0
    row = compare_periods(a, b).iloc[0]
    assert row["mean_side_yd_change"] == pytest.approx(2)
    assert row["mean_side_yd_change_pct"] is None


def test_zero_percentage_baseline_retains_rolling_yard_delta():
    a = shots(n=20, carry=0, side=0)
    a["carry_yd"] = 0.0
    a["carry_side_yd"] = [(-1) ** i for i in range(20)]
    b = shots(n=20, carry=100, side=0)
    b["carry_side_yd"] = [(-1) ** i for i in range(20)]
    row = compare_periods(a, b).iloc[0]
    assert row["a_rolling_spread_pct"] is None
    assert row["rolling_spread_yd_change"] is not None
    assert row["rolling_spread_pct_change_yd"] == row["rolling_spread_yd_change"]


def test_period_summary_exposes_rolling_yards_alongside_percentage():
    row = period_summary(shots(n=20)).iloc[0]
    assert row["rolling_spread_yd"] is not None
    assert row["rolling_spread_pct"] is not None
    assert row["rolling_spread_yd_n"] == row["rolling_spread_pct_n"]


def test_rolling_resets_at_long_gap_and_chart_breaks_on_calendar_axis():
    frame = pd.concat([
        shots(day="2026-01-01", n=6),
        shots(day="2026-07-01", n=6, start=6),
    ], ignore_index=True)
    result = rolling(frame, window=3)
    assert result["spread_yd"].iloc[:3].isna().all()
    assert result["spread_yd"].iloc[6:9].isna().all()
    fig = rolling_spread(result)
    trace = fig["data"][0]
    assert fig["layout"]["xaxis"]["type"] == "date"
    assert None in trace["x"]
    assert trace["customdata"][0][0] == "2026-01-01"
    assert trace["customdata"][-1][0] == "2026-07-01"


def test_rolling_keeps_positions_for_multiple_clubs():
    frame = pd.concat([shots("7 Iron", n=5), shots("PW", n=5, start=5)],
                      ignore_index=True)
    result = rolling(frame, window=3)
    assert len(result) == 10
    assert result.index.is_unique
    assert result["club"].value_counts().to_dict() == {"7 Iron": 5, "PW": 5}
    assert result.groupby("club")["shot_id"].apply(list).to_dict() == {
        "7 Iron": [f"report-2026-01-01-7 Iron-{i}" for i in range(5)],
        "PW": [f"report-2026-01-01-PW-{i}" for i in range(5, 10)],
    }


def test_deterministic_order_for_timestamp_ties():
    frame = pd.concat([
        shots(day="2026-01-01", n=2, report="r-b", start=0),
        shots(day="2026-01-01", n=2, report="r-a", start=2),
    ], ignore_index=True)
    frame["shot_time"] = "10:00"
    first = rolling(frame, window=3)
    second = rolling(frame.sample(frac=1, random_state=4), window=3)
    assert first[["report_id", "shot_id"]].equals(second[["report_id", "shot_id"]])


def make_client(tmp_path):
    store = Store(tmp_path / "shotledger.db")
    store.upsert_report("r1")
    store.upsert_report("r2")
    rows = []
    for frame in (shots(day="2026-01-01", n=5),
                  shots(day="2026-02-01", n=5, carry=110),
                  shots("PW", day="2026-02-01", n=5, carry=80)):
        for row in frame.to_dict("records"):
            row.update(report_id=row["report_id"], club_speed_mph=80.0)
            rows.append(row)
    # Use the actual report ids expected by the store.
    for row in rows:
        row["report_id"] = "r1" if row["session_date"] == "2026-01-01" else "r2"
    store.append_shots(rows)
    return TestClient(create_app(tmp_path))


def test_trends_api_and_page_compare_explicit_ranges(tmp_path):
    client = make_client(tmp_path)
    query = ("?period_a_from=2026-01-01&period_a_to=2026-01-01"
             "&period_b_from=2026-02-01&period_b_to=2026-02-01")
    response = client.get("/api/trends" + query)
    assert response.status_code == 200
    payload = response.json()
    assert payload["period_a"] == ["2026-01-01", "2026-01-01"]
    comparison = {row["club"]: row for row in payload["comparison"]}
    assert comparison["7 Iron"]["a_shots"] == 5
    assert comparison["7 Iron"]["b_practice_dates"] == 1
    assert comparison["PW"]["a_shots"] == 0
    json.dumps(payload, allow_nan=False)

    page = client.get("/trends" + query)
    assert page.status_code == 200
    assert "Observed changes" in page.text
    assert "Period A" in page.text and "Period B" in page.text
    assert "improving" not in page.text.lower()
    assert "confidence badge" not in page.text.lower()
    assert "Pooled rolling spread by calendar date" in page.text


def test_trends_page_rejects_overlapping_comparison_ranges(tmp_path):
    client = make_client(tmp_path)
    response = client.get(
        "/trends?period_a_from=2026-01-01&period_a_to=2026-02-01"
        "&period_b_from=2026-02-01&period_b_to=2026-03-01")
    assert response.status_code == 200
    assert "must be disjoint" in response.text
    assert client.get("/api/trends?period_a_from=2026-01-01").status_code == 400
