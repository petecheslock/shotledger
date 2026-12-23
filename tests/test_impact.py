import json
import math
import re

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from raw_archive import skip_without_archive
from shotledger.api import create_app
from shotledger.clubs import club_family, sort_clubs
from shotledger.impact import (CENTRE_RADIUS_MM, GRID_EXTENT_MM, GRID_STEP_MM,
                               build_impact_view, impact_pair_mm)
from shotledger.store import Store


def row(shot_id, offset=0.0, height=0.0, club="7 Iron", date="2026-12-01"):
    return {
        "report_id": "r1", "shot_id": shot_id, "session_date": date,
        "shot_time": "10:00:00", "club": club, "handedness": "Right",
        "impact_offset": offset, "impact_height": height, "carry_yd": 150.0,
        "club_speed_mph": 80.0,
    }


def test_metres_to_mm_zero_centre_and_signs_are_preserved():
    offset, height = impact_pair_mm(row("centre", 0.0, 0.0))
    assert (offset, height) == (0.0, 0.0)
    offset, height = impact_pair_mm(row("toe-high", 0.0123, -0.0456))
    assert offset == pytest.approx(12.3)
    assert height == pytest.approx(-45.6)
    # Positive values retain their TrackMan toe/high meaning. Screen inversion
    # is explicitly centre_y - height_mm and never mutates stored values.
    source = row("signs", 0.001, 0.002)
    impact_pair_mm(source)
    assert source["impact_offset"] == 0.001 and source["impact_height"] == 0.002


@pytest.mark.parametrize("offset,height", [
    (None, 0.001), (0.001, None), (float("nan"), 0.001),
    (0.001, float("inf")), ("not-a-number", 0.001), (True, 0.001),
    (pd.NA, 0.001), (0.001, pd.NaT),
])
def test_invalid_or_incomplete_pairs_have_no_dot_and_are_counted_once(offset, height):
    result = build_impact_view(pd.DataFrame([
        row("valid", 0.003, -0.004), row("invalid", offset, height),
    ]))
    summary = result["summary"]
    assert summary["shots"] == 2          # the original shot stays in scope
    assert summary["missing_impact"] == 1  # and is reported exactly once
    assert summary["all_strikes"] == 1    # but never double-counted as a strike
    assert summary["strikes"] == 1
    assert summary["median_offset_mm"] == pytest.approx(3.0)
    assert summary["mean_radial_mm"] == pytest.approx(5.0)
    assert [p["shot_id"] for p in result["points"]] == ["valid"]
    json.dumps(result, allow_nan=False)


def test_centre_mode_is_default_and_radius_is_inclusive():
    edges = [row("inside", 0.0, 0.015), row("edge", 0.0, 0.016),
             row("outside", 0.0, 0.0161)]
    centre = build_impact_view(pd.DataFrame(edges))
    assert centre["mode"] == "centre"
    assert centre["centre_radius_mm"] == CENTRE_RADIUS_MM == 16.0
    assert centre["summary"]["strikes"] == 2
    assert centre["summary"]["all_strikes"] == 3
    all_mode = build_impact_view(pd.DataFrame(edges), mode="all")
    assert all_mode["summary"]["strikes"] == 3
    with pytest.raises(ValueError):
        build_impact_view(pd.DataFrame(edges), mode="bogus")


def test_point_radial_mm_and_summary_medians_use_the_active_mode():
    points = [(0.0, 0.0), (0.006, 0.008), (0.020, 0.0), (-0.030, 0.0)]
    result = build_impact_view(pd.DataFrame(
        [row(f"p{i}", o, h) for i, (o, h) in enumerate(points)]))
    assert [p["radial_mm"] for p in result["points"]] == \
        pytest.approx([0.0, 10.0, 20.0, 30.0])
    # centre mode keeps the first two points: median offset (0+6)/2 = 3 mm.
    assert result["summary"]["median_offset_mm"] == pytest.approx(3.0)
    assert result["summary"]["median_height_mm"] == pytest.approx(4.0)
    assert result["summary"]["mean_radial_mm"] == pytest.approx(5.0)
    all_mode = build_impact_view(pd.DataFrame(
        [row(f"p{i}", o, h) for i, (o, h) in enumerate(points)]), mode="all")
    # Sorted offsets: -30, 0, 6, 20 → median is the mean of the two middles.
    assert all_mode["summary"]["median_offset_mm"] == pytest.approx(3.0)
    assert all_mode["summary"]["median_height_mm"] == pytest.approx(0.0)
    assert all_mode["summary"]["mean_radial_mm"] == pytest.approx(15.0)


def test_empty_view_is_json_safe_and_ships_the_neutral_grid():
    empty = build_impact_view(pd.DataFrame())
    assert empty["summary"]["shots"] == 0
    assert empty["summary"]["mean_radial_mm"] is None
    assert empty["view"] == "face_grid"
    assert empty["grid"] == {"extent_mm": GRID_EXTENT_MM, "step_mm": GRID_STEP_MM}
    assert "density" not in empty and "face" not in empty
    assert "shot_list" not in empty
    json.dumps(empty, allow_nan=False)


def test_mean_and_median_agree_on_symmetric_pairs():
    result = build_impact_view(pd.DataFrame([
        row("a", 0.003, 0.004), row("b", -0.003, -0.004),
    ]))
    assert result["summary"]["median_offset_mm"] == 0.0
    assert result["summary"]["median_height_mm"] == 0.0
    assert result["summary"]["mean_radial_mm"] == pytest.approx(5.0)


@pytest.mark.parametrize("name,family", [
    ("Driver", "driver"), ("3 Wood", "fairway"), ("4 Hybrid", "fairway"),
    ("7 Iron", "iron"), ("50 Wedge", "wedge"),
    ("Putter", None), ("Unknown", None), ("Mystery Club", None),
])
def test_family_selection(name, family):
    assert club_family(name) == family


def test_club_selector_uses_canonical_order_and_keeps_all_points():
    clubs = ["50 Wedge", "Driver", "7 Iron", "3 Wood", "Pitching Wedge"]
    rows = [row(f"s{i}", club="7 Iron") for i in range(201)]
    result = build_impact_view(pd.DataFrame(rows), selected_club="7 Iron",
                               all_clubs=clubs)
    assert result["clubs"] == sort_clubs(clubs)
    assert result["club"] == "7 Iron"
    fallback = build_impact_view(pd.DataFrame(rows), selected_club="Not A Club",
                                 all_clubs=clubs)
    assert fallback["club"] == "Not A Club"
    assert fallback["summary"]["strikes"] == 0
    # Every valid point stays in the API: hit-testing and mode switching are
    # client-side, so all-strikes context costs no second request.
    assert len(result["points"]) == 201
    assert "shot_list" not in result
    assert result["summary"]["all_strikes"] == 201


@pytest.fixture
def impact_client(tmp_path):
    store = Store(tmp_path / "shotledger.db")
    rows = [
        row("old-valid", 0.001, 0.002, date="2026-11-01"),
        row("new-valid", -0.002, 0.003, date="2026-12-01"),
        row("new-missing", None, None, date="2026-12-01"),
        row("other-club", 0.004, -0.005, club="Driver", date="2026-12-01"),
    ]
    for item in rows:
        item["report_id"] = "old" if item["session_date"] == "2026-11-01" else "new"
    for report_id, date in (("old", "2026-11-01"), ("new", "2026-12-01")):
        store.upsert_report(report_id, session_date=date)
    store.append_shots(rows)
    return TestClient(create_app(tmp_path))


def test_impact_api_page_filters_openapi_static_and_hidden_shots(impact_client):
    all_result = impact_client.get("/api/impact").json()
    assert all_result["club"] == "Driver"
    assert all_result["summary"]["strikes"] == 1
    assert impact_client.get("/api/impact?clubs=ignored").status_code == 200

    latest = impact_client.get("/api/impact?scope=latest&club=7%20Iron").json()
    assert latest["summary"] == {
        "shots": 2, "strikes": 1, "centre_strikes": 1, "all_strikes": 1,
        "missing_impact": 1,
        "sessions": 1, "date_from": "2026-12-01", "date_to": "2026-12-01",
        "median_offset_mm": -2.0, "median_height_mm": 3.0,
        "mean_radial_mm": pytest.approx(math.hypot(2.0, 3.0)),
    }
    assert [p["shot_id"] for p in latest["points"]] == ["new-valid"]
    for query in ("from=2026-11-01&to=2026-11-01", "since=2026-11-01&to=2026-11-01"):
        scoped = impact_client.get(f"/api/impact?{query}&club=7%20Iron").json()
        assert [p["shot_id"] for p in scoped["points"]] == ["old-valid"]
    assert impact_client.get("/impact?from=2026-12-31&to=2026-01-01").status_code == 400
    assert impact_client.get("/api/impact?scope=latest&from=2026-12-01").status_code == 400
    assert impact_client.get("/api/impact?mode=centre").status_code == 200
    assert impact_client.get("/api/impact?mode=all").status_code == 200
    assert impact_client.get("/api/impact?mode=bogus").status_code == 400
    assert impact_client.get("/impact?mode=bogus").status_code == 400
    assert impact_client.get("/impact?mode=all").status_code == 200

    page = impact_client.get("/impact?club=7%20Iron")
    assert page.status_code == 200
    assert page.context["result"] == impact_client.get("/api/impact?club=7%20Iron").json()
    assert 'href="/impact"' in page.text
    assert 'id="impact-canvas"' in page.text and 'role="img"' in page.text
    assert "coordinate field" in page.text and "not</b> your club" in page.text
    assert "visually gated" not in page.text      # density release is gone
    assert "Representative" not in page.text      # so is the invented face outline
    assert 'id="impact-toggles"' in page.text
    assert "Centre strikes" in page.text and "All shots" in page.text
    assert 'id="impact-summary-table"' not in page.text
    assert "new-missing" not in page.text
    assert not re.search(r"[:\[,\s](?:NaN|-?Infinity)[,\]\}\s]", page.text)
    assert impact_client.get("/static/impact.js").status_code == 200
    assert impact_client.get("/static/faces/iron.png").status_code == 404

    schema = impact_client.get("/api/openapi.json").json()
    params = schema["paths"]["/api/impact"]["get"]["parameters"]
    assert {"scope", "since", "from", "to", "club", "mode"} <= {p["name"] for p in params}

    impact_client.post("/api/reports/new/shots/hide",
                       json={"shot_ids": ["new-valid"]},
                       headers={"origin": "http://testserver"})
    hidden = impact_client.get("/api/impact?scope=latest&club=7%20Iron").json()
    assert hidden["summary"]["shots"] == 1
    assert hidden["summary"]["all_strikes"] == 0
    assert hidden["points"] == []


def test_empty_and_missing_impact_pages_have_explicit_states(tmp_path):
    empty = TestClient(create_app(tmp_path))
    response = empty.get("/impact")
    assert response.status_code == 200
    assert "No shots match this scope and club" in response.text

    store = Store(tmp_path / "shotledger.db")
    store.upsert_report("r1", session_date="2026-12-01")
    missing = row("missing", None, None)
    missing.update(report_id="r1")
    store.append_shots([missing])
    response = empty.get("/impact")
    assert response.status_code == 200
    assert "Impact data is unavailable" in response.text
    assert "impact coordinates are missing" in response.text


def test_no_centre_strikes_page_offers_the_all_context(tmp_path):
    store = Store(tmp_path / "shotledger.db")
    store.upsert_report("r1", session_date="2026-12-01")
    far = row("far", 0.03, 0.0)  # ~30 mm from centre: never a centre strike
    far.update(report_id="r1")
    store.append_shots([far])
    client = TestClient(create_app(tmp_path))
    centre_page = client.get("/impact")
    assert "No centre strikes" in centre_page.text
    assert "Show all 1 strikes" in centre_page.text
    all_page = client.get("/impact?mode=all")
    assert 'id="impact-canvas"' in all_page.text


# ---------------------------------------------------------------------------
# The real archive: the release goal is a useful per-club centre-strike map
# over the user's actual data, so the oracle lives on the archive itself.
# ---------------------------------------------------------------------------

@skip_without_archive()
def test_raw_archive_seven_iron_strikes_and_page(archived_store, tmp_path):
    store = archived_store(data_dir=tmp_path)
    client = TestClient(create_app(tmp_path))

    result = client.get("/api/impact?club=7%20Iron").json()
    # The archive holds 92 usable 7 Iron impact points; 82 are centre strikes.
    assert result["summary"]["centre_strikes"] == 82
    assert result["summary"]["all_strikes"] == 92
    assert result["family"] == "iron"
    assert result["view"] == "face_grid"
    assert len(result["points"]) == 92
    assert all(p["offset_mm"] is not None for p in result["points"])

    page = client.get("/impact?club=7%20Iron")
    assert page.status_code == 200
    assert "<h2>Strike summary</h2>" not in page.text   # the table release is gone
    assert "<table" not in page.text.split("<main>")[1].split("</main>")[0]
    assert 'id="impact-summary-table"' not in page.text
    # Median stats render from the same payload the dots ship with.
    assert page.context["result"]["summary"]["median_offset_mm"] is not None

    # Sparse clubs simply have few dots — no gate, no explanation panel.
    sparse = client.get("/api/impact?club=5%20Wood").json()
    assert sparse["summary"]["centre_strikes"] == 3
    sparse_page = client.get("/impact?club=5%20Wood")
    assert sparse_page.status_code == 200

    # All-shots mode widens the dot set client-side from the same payload;
    # the page never needs a second fetch to switch dots.
    all_mode = client.get("/api/impact?club=7%20Iron&mode=all").json()
    assert all_mode["summary"]["strikes"] == 92
    assert all_mode["points"] == result["points"]
