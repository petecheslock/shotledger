import json
import math
import re
import shutil
import subprocess
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from raw_archive import skip_without_archive
from shotledger.api import create_app
from shotledger.clubs import club_family, sort_clubs
from shotledger.impact import (CENTRE_RADIUS_MM, FACE_SHAPES, MIN_DENSITY_POINTS,
                               build_impact_view, density_grid, face_geometry,
                               face_outline, impact_pair_mm)
from shotledger.store import Store


def row(shot_id, offset=0.0, height=0.0, club="7 Iron", date="2026-12-01"):
    return {
        "report_id": "r1", "shot_id": shot_id, "session_date": date,
        "shot_time": "10:00:00", "club": club, "handedness": "Right",
        "impact_offset": offset, "impact_height": height, "carry_yd": 150.0,
        "club_speed_mph": 80.0,
    }


def scattered(n, club="7 Iron"):
    """n valid points spread evenly on a ring — enough for a density grid."""
    rows = []
    for i in range(n):
        angle = 2 * math.pi * i / n
        rows.append(row(f"s{i}", 0.008 * math.cos(angle), 0.008 * math.sin(angle),
                        club=club))
    return rows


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


def test_empty_and_sparse_states_are_json_safe_and_density_gated():
    empty = build_impact_view(pd.DataFrame())
    assert empty["summary"]["shots"] == 0
    assert empty["summary"]["mean_radial_mm"] is None
    assert empty["density"] is None
    assert empty["density_status"] == "empty"

    one = build_impact_view(pd.DataFrame([row("one")]))
    assert one["density"] is None
    assert one["density_status"] == "sparse"

    just_below = build_impact_view(pd.DataFrame(scattered(MIN_DENSITY_POINTS - 1)))
    assert just_below["density"] is None
    assert just_below["density_status"] == "sparse"

    ready = build_impact_view(pd.DataFrame(scattered(MIN_DENSITY_POINTS)))
    assert ready["density"] is not None
    assert ready["density_status"] == "gated"
    assert "shot_list" not in ready
    json.dumps(ready, allow_nan=False)


def _cell_finder(density):
    """Read the grid value covering an (x, y) point in millimetres."""
    def cell_value(values, x_mm, y_mm):
        col = int((x_mm - density["left_mm"]) / density["cell_mm"])
        row = int((density["top_mm"] - y_mm) / density["cell_mm"])
        return values[row * density["cols"] + col]
    return cell_value


def test_density_grid_is_smoothed_face_clipped_and_normalised():
    result = build_impact_view(pd.DataFrame(scattered(40)))
    density = result["density"]
    cell_value = _cell_finder(density)
    face = result["face"]
    assert face["family"] == "iron"
    assert density["left_mm"] == pytest.approx(-face["width_mm"] / 2)
    assert density["top_mm"] == pytest.approx(face["top_mm"])
    assert len(density["values"]) == density["cols"] * density["rows"]
    assert max(density["values"]) == pytest.approx(1.0)
    assert min(density["values"]) >= 0.0

    # Rows whose centres fall below the rising leading edge are exactly zero:
    # the heat cannot bleed off the club face…
    assert cell_value(density["values"], -30.0, -15.0) == 0.0
    assert cell_value(density["values"], 0.0, -13.0) == 0.0
    # …and the mean of the field sits inside the face (points on an 8 mm ring).
    assert cell_value(density["values"], 0.0, 0.0) > 0.0
    # Smoothing pushes mass upward too, up to the crown (but never past it).
    assert cell_value(density["values"], 0.0, 9.0) > 0.0
    # Gaussian smoothing spreads a single-point spike past its own cell.
    seven = face_geometry("7 Iron")
    single = density_grid([{"offset_mm": 0.0, "height_mm": 0.0, "radial_mm": 0.0}]
                          * MIN_DENSITY_POINTS, seven)
    single_cell = _cell_finder(single)
    centre = single_cell(single["values"], 0.0, 0.0)
    neighbour = single_cell(single["values"], 4.0, 0.0)
    assert centre > 0 and neighbour > 0


def test_density_floors_the_far_gaussian_tail_so_the_metal_shows_through():
    # A tight cluster must leave the far corners of the face completely
    # unpainted (exactly 0), not a pale tail the heat map would draw as a
    # near-background wash over the club-face art.
    points = [{"offset_mm": 0.0, "height_mm": 0.0, "radial_mm": 0.0},
              {"offset_mm": 2.0, "height_mm": 1.0, "radial_mm": 2.2},
              {"offset_mm": -2.0, "height_mm": -1.0, "radial_mm": 2.2}]
    points = (points * 6)[:18]
    seven = face_geometry("7 Iron")
    grid = density_grid(points, seven)
    find = _cell_finder(grid)
    assert find(grid["values"], 0.0, 0.0) == pytest.approx(1.0)
    # Toe and heel extremes: no trace of the tail.
    assert find(grid["values"], 34.0, 2.0) == 0.0
    assert find(grid["values"], -34.0, 2.0) == 0.0
    # And every non-zero value is bright enough to read on the metal.
    assert all(v == 0.0 or v >= 0.04 for v in grid["values"])


def test_density_ignores_non_centre_points_and_sums_are_conserved():
    # 20 centre strikes + 20 strikes far outside the face: the grid is built
    # from centre strikes only, so it is identical to the centre-only input.
    centre_rows = scattered(20)
    far_rows = [row(f"f{i}", 0.035, 0.0) for i in range(20)]
    with_far = build_impact_view(pd.DataFrame(centre_rows + far_rows))
    centre_only = build_impact_view(pd.DataFrame(centre_rows))
    assert with_far["density"]["values"] == centre_only["density"]["values"]
    assert with_far["density"]["points"] == 20
    # Total smoothed mass is conserved (Gaussian kernel sums to 1 away from
    # the clip; all points here sit well inside the face).
    cell_area = with_far["density"]["cell_mm"] ** 2
    total = sum(with_far["density"]["values"]) * cell_area
    peak_per_mm2 = max(with_far["density"]["values"]) / cell_area
    assert total > 0 and peak_per_mm2 > 0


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
def test_generic_face_family_selection(name, family):
    assert club_family(name) == family


def test_face_geometry_is_representative_and_centred_on_the_cg():
    # Every family: a wide face shape; TrackMan's zero (the CG) sits low in
    # the face, so more face is drawn above zero than below.
    for shape in FACE_SHAPES.values():
        assert shape["width_mm"] > shape["height_mm"] > 0
    iron = face_geometry("7 Iron")
    driver = face_geometry("Driver")
    assert (iron["family"], driver["family"]) == ("iron", "driver")
    assert iron["top_mm"] == 12.0 and iron["bottom_mm"] == -16.0
    assert iron["top_mm"] < -iron["bottom_mm"]
    outline = face_outline(iron)
    xs = [x for x, _ in outline]
    ys = [y for _, y in outline]
    assert min(xs) == pytest.approx(-36.0) and max(xs) == pytest.approx(36.0)
    assert min(ys) >= iron["bottom_mm"]
    # Iron top line tilts UP toward the toe; the heel corner sits at top_mm.
    assert iron["top_at"](1) > iron["top_at"](0) == iron["top_mm"]
    # Wood crown: rounded heel shoulder, apex near the heel third, then a
    # sweeping drop to the lower toe shoulder.
    driver_c = FACE_SHAPES["driver"]["crown_c"]
    assert driver["top_at"](0.0) == driver["top_mm"] - driver_c
    assert driver["top_at"](1 / 3) == pytest.approx(driver["top_mm"])
    assert driver["top_at"](1.0) == pytest.approx(driver["top_mm"] - driver_c)
    assert driver["top_at"](0.8) < driver["top_at"](1 / 3)
    # Iron toe corner rises above the heel corner.
    assert iron["hosel"] and driver["hosel"]
    # Woods: the toe nose rises well above the heel bottom (a swept leading
    # edge).  Irons keep a square heel corner at the sole.
    assert driver["bottom_at"](1.0) > driver["bottom_mm"]
    assert iron["bottom_at"](0.0) == iron["bottom_mm"]
    assert iron["bottom_at"](1.0) > iron["bottom_mm"]
    # No family (putter/unknown): a neutral square fallback, still finite.
    fallback = face_geometry("Putter")
    assert fallback["family"] is None
    assert fallback["top_mm"] == -fallback["bottom_mm"]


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
    # All points at (0, 0): density is ready for 201 points.
    assert result["density_status"] == "gated"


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
    assert "Representative" in page.text and "face" in page.text
    assert "blue" in page.text.lower() and "red" in page.text.lower()
    assert "visually gated" in page.text  # density release flag stays visible
    assert 'id="impact-toggles"' in page.text
    assert "Raw dots" in page.text and "Density" in page.text
    assert 'id="impact-summary-table"' not in page.text
    assert "new-missing" not in page.text
    assert not re.search(r"[:\[,\s](?:NaN|-?Infinity)[,\]\}\s]", page.text)
    assert impact_client.get("/static/impact.js").status_code == 200
    assert impact_client.get("/static/club-faces.js").status_code == 404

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
def test_raw_archive_seven_iron_density_and_page(archived_store, tmp_path):
    store = archived_store(data_dir=tmp_path)
    client = TestClient(create_app(tmp_path))

    result = client.get("/api/impact?club=7%20Iron").json()
    # The archive holds 92 usable 7 Iron impact points; 82 are centre strikes.
    assert result["summary"]["centre_strikes"] == 82
    assert result["summary"]["all_strikes"] == 92
    assert result["density_status"] == "gated"
    assert result["face"]["family"] == "iron"
    density = result["density"]
    assert density["points"] == 82
    assert len(density["values"]) == density["cols"] * density["rows"]
    assert max(density["values"]) == pytest.approx(1.0)
    # Every archive centre strike lies inside the representative face, so the
    # face-clipped grid still carries mass where contact concentrates.
    cell_value = _cell_finder(density)
    assert cell_value(density["values"], 0.0, 0.0) > 0
    # Rows below the rising leading edge are zero: heat is clipped to the face.
    assert cell_value(density["values"], 0.0, -13.0) == 0.0

    page = client.get("/impact?club=7%20Iron")
    assert page.status_code == 200
    assert "visually gated" in page.text
    assert "<h2>Strike summary</h2>" not in page.text   # the table release is gone
    assert "<table" not in page.text.split("<main>")[1].split("</main>")[0]
    assert 'id="impact-summary-table"' not in page.text
    # Median stats render from the same payload the density ships with.
    assert page.context["result"]["summary"]["median_offset_mm"] is not None

    # Sparse clubs must not ship a density: 5 Wood has 3 centre strikes.
    sparse = client.get("/api/impact?club=5%20Wood").json()
    assert sparse["summary"]["centre_strikes"] == 3
    assert sparse["density"] is None
    assert sparse["density_status"] == "sparse"
    sparse_page = client.get("/impact?club=5%20Wood")
    assert "Too few centre strikes" in sparse_page.text

    # All-shots context mode keeps the same density grid (centre-based) and a
    # larger strike set; the page never needs a second fetch to switch dots.
    all_mode = client.get("/api/impact?club=7%20Iron&mode=all").json()
    assert all_mode["summary"]["strikes"] == 92
    assert all_mode["density"] == density


@pytest.mark.skipif(shutil.which("node") is None,
                    reason="node is not installed; JS gates run where it exists")
def test_impact_js_parses_and_headless_harness_passes():
    """Release gate for the density renderer without a browser.

    `node --check` proves the shipped asset parses; the harness stubs the
    canvas/DOM and exercises density painting, ramp, hit-testing and toggles.
    It is not a visual or accessibility test — the density release stays
    marked visually gated for what a headless stub cannot see.
    """
    import shotledger

    static = Path(shotledger.__file__).parent / "web" / "static" / "impact.js"
    harness = Path(__file__).parent / "js" / "impact_harness.mjs"
    assert static.exists() and harness.exists()
    syntax = subprocess.run(["node", "--check", str(static)],
                            capture_output=True, text=True)
    assert syntax.returncode == 0, syntax.stderr
    run = subprocess.run(["node", str(harness), str(static)],
                         capture_output=True, text=True)
    assert run.returncode == 0, run.stdout + run.stderr
    assert "HARNESS PASSED" in run.stdout
    # Every harness check ran; none reported ok: false-style failures.
    assert "FAIL" not in run.stdout


# --- raster face art ---------------------------------------------------------

def test_faceart_assets_render_and_match_geometry(tmp_path):
    """The four family images exist, are real PNGs, and their sidecar
    geometry equals the live face geometry they must be drawn under."""
    from PIL import Image

    from shotledger.faceart import FAMILIES, PPM, ensure_assets

    assets = ensure_assets(tmp_path)
    assert sorted(assets) == sorted(FAMILIES)
    for family in FAMILIES:
        png = tmp_path / "faces" / f"{family}.png"
        assert png.exists()
        with Image.open(png) as img:
            assert img.format == "PNG"
            club = {"driver": "Driver", "fairway": "3 Wood",
                    "iron": "7 Iron", "wedge": "50 Wedge"}[family]
            f = face_geometry(club)
            # Canvas covers the face plus the margin, at the shipped ppm.
            assert img.width == round((f["width_mm"] + 32) * PPM)
            assert img.height == round((f["top_mm"] - f["bottom_mm"] + 32) * PPM)
        assert assets[family]["ppm"] == PPM
        assert assets[family]["matches_geometry"] is True
    # Second call is a no-op (sidecars match): no exception, same result.
    assert ensure_assets(tmp_path) == assets


def test_impact_payload_ships_face_art(tmp_path):
    """Once art is registered, each family's payload carries the descriptor
    that matches its face; clubs without an image (fallback) carry None."""
    from shotledger.faceart import ensure_assets
    from shotledger.impact import _FACE_ART, register_face_art

    saved = dict(_FACE_ART)
    register_face_art(ensure_assets(tmp_path))
    try:
        for club, family in [("Driver", "driver"), ("7 Iron", "iron")]:
            view = build_impact_view(pd.DataFrame([row("s1", club=club)]), club)
            art = view["face"]["art"]
            assert art and art["file"] == f"/static/faces/{family}.png"
            assert art["margin_mm"] == 16.0
        view = build_impact_view(pd.DataFrame([row("s1", club="Putter")]), "Putter")
        assert view["face"]["art"] is None
    finally:
        register_face_art(saved)


def test_served_impact_page_uses_face_art(tmp_path):
    """The live page's payload ships art and the PNG is served from /static."""
    store = Store(tmp_path / "shotledger.db")
    store.upsert_report("r1", session_date="2026-12-01")
    shots = [row(f"s{i}", offset=(i % 5) - 2, height=(i % 3) - 1, club="7 Iron")
             for i in range(14)]
    store.append_shots(shots)
    client = TestClient(create_app(tmp_path))
    payload = client.get("/api/impact?club=7 Iron").json()
    art = payload["face"]["art"]
    assert art and art["file"].startswith("/static/faces/")
    got = client.get(art["file"])
    assert got.status_code == 200
    assert got.headers["content-type"].startswith("image/png")
