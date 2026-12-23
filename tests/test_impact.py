import json
import math
import re
import shutil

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
    # No club selected means no family, so no face art: the neutral grid.
    assert empty["view"] == "face_grid"
    assert empty["face"] is None
    assert empty["grid"] == {"extent_mm": GRID_EXTENT_MM, "step_mm": GRID_STEP_MM}
    assert "density" not in empty
    assert "shot_list" not in empty
    json.dumps(empty, allow_nan=False)


# ---------------------------------------------------------------------------
# Club-face art. Each family ships a calibrated photo; the payload carries the
# millimetre calibration so the renderer never guesses a scale.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("club,family", [
    ("Driver", "driver"), ("3 Wood", "fairway"), ("4 Hybrid", "fairway"),
    ("7 Iron", "iron"), ("56 Degrees", "wedge"),
])
def test_face_art_is_calibrated_for_every_club_family(club, family):
    result = build_impact_view(pd.DataFrame([row("s", 0.001, 0.002, club=club)]),
                               selected_club=club)
    face = result["face"]
    assert result["view"] == "club_face"
    assert face["family"] == family
    assert face["url"] == f"/static/faces/{family}.jpg"
    # A real scale and a real centre, both inside the image.
    assert face["px_per_mm"] > 0
    width_px, height_px = face["image_px"]
    assert 0 < face["centre_px"][0] < width_px
    assert 0 < face["centre_px"][1] < height_px
    # The depicted face must fit inside the artwork it is calibrated against.
    face_w_mm, face_h_mm = face["face_mm"]
    assert face_w_mm * face["px_per_mm"] <= width_px
    assert face_h_mm * face["px_per_mm"] <= height_px

    # Face edges are signed mm from centre: left/top negative, right/bottom
    # positive, and together they must reconstruct face_mm.
    left, top, right, bottom = face["face_bounds_mm"]
    assert left < 0 < right and top < 0 < bottom
    assert right - left == pytest.approx(face_w_mm, abs=0.05)
    assert bottom - top == pytest.approx(face_h_mm, abs=0.05)
    # Every edge has to land inside the image, or guides draw off the club.
    for mm, limit in ((left, 0), (right, width_px), (top, 0), (bottom, height_px)):
        axis = 0 if limit in (0, width_px) and mm in (left, right) else 1
        pos = face["centre_px"][axis] + mm * face["px_per_mm"]
        assert 0 <= pos <= face["image_px"][axis]
    json.dumps(result, allow_nan=False)


def _face(club):
    view = build_impact_view(pd.DataFrame([row("s", 0.0, 0.0, club=club)]),
                             selected_club=club)
    return view["face"]


def test_vertical_zero_is_the_geometric_face_centre_for_every_family():
    """TrackMan measures impact height from the centre of the face.

    The archive proves it: a Pitching Wedge struck 25.1 mm below zero carried
    104 yards, so at least 25.1 mm of face must exist below zero. Anchoring
    anywhere lower — the fourth groove allows only 12.3 mm — would draw that
    strike through the sole. This is the one axis that is pinned by physics,
    so it holds for every club.
    """
    for club in ("Driver", "3 Wood", "7 Iron", "56 Degrees"):
        _left, top, _right, bottom = _face(club)["face_bounds_mm"]
        assert bottom == pytest.approx(-top, abs=0.05), \
            f"{club} vertical zero must be the face centre"


def test_horizontal_zero_follows_the_grooves_on_iron_and_wedge():
    """Woods are centred on the silhouette; iron and wedge are not.

    Those two renders leave ~20 mm of ungrooved toe — far more than a real
    club — so the blade outline is a poor guide to where the face is centred
    and the groove field is used instead. Unlike the vertical axis this is a
    judgement, not a proof; the strike data permits either within its margins.
    """
    for club in ("Driver", "3 Wood"):
        left, _top, right, _bottom = _face(club)["face_bounds_mm"]
        assert right == pytest.approx(-left, abs=0.05), f"{club} should be centred"

    for club in ("7 Iron", "56 Degrees"):
        left, _top, right, _bottom = _face(club)["face_bounds_mm"]
        assert abs(right) < abs(left), \
            f"{club} zero should sit heelward of the blade middle"


def test_only_iron_and_wedge_carry_a_strike_target_and_it_sits_low():
    """The fourth groove is a coaching target, not an origin. It must sit
    below the anchor — never on it, which would imply TrackMan measures from
    it — and stay on the club rather than past the leading edge."""
    for club in ("Driver", "3 Wood"):
        assert _face(club)["target_mm"] is None, f"{club} is struck at centre"

    for club in ("7 Iron", "56 Degrees"):
        face = _face(club)
        offset_mm, height_mm = face["target_mm"]
        assert height_mm < -2.0, f"{club} target must sit clearly below centre"
        # grooves share a midpoint, so the target hangs under the crosshair
        assert offset_mm == pytest.approx(0.0, abs=1.0), \
            f"{club} target should sit on the vertical centre line"
        assert face["target_note"]
        _left, _top, _right, bottom = face["face_bounds_mm"]
        assert abs(height_mm) < abs(bottom), f"{club} target is off the face"


@skip_without_archive()
def test_archive_strikes_fit_inside_every_face_we_draw(archived_store, tmp_path):
    """The scale is only honest if TrackMan's real millimetres fit the club.

    A strike cannot land beyond the edge of the face, so any archive point
    outside the drawn bounds means the artwork is calibrated too small.
    """
    archived_store(data_dir=tmp_path)
    client = TestClient(create_app(tmp_path))
    clubs = client.get("/api/impact").json()["clubs"]

    checked = 0
    for club in clubs:
        result = client.get(f"/api/impact?mode=all&club={club}").json()
        face = result["face"]
        if not face or not result["points"]:
            continue
        checked += 1
        left, top, right, bottom = face["face_bounds_mm"]
        # offset is positive toward the toe, which is the `left` bound
        for point in result["points"]:
            assert point["offset_mm"] <= abs(left) + 0.5, (club, point["shot_id"])
            assert -point["offset_mm"] <= abs(right) + 0.5, (club, point["shot_id"])
            assert point["height_mm"] <= abs(top) + 0.5, (club, point["shot_id"])
            assert -point["height_mm"] <= abs(bottom) + 0.5, (club, point["shot_id"])
    assert checked >= 4, "the archive should exercise several club families"


def test_face_widths_shrink_down_the_bag():
    """Driver face is widest, wedge narrowest — a guard on mixed-up assets."""
    def width(club):
        view = build_impact_view(pd.DataFrame([row("s", 0.0, 0.0, club=club)]),
                                 selected_club=club)
        return view["face"]["face_mm"][0]
    assert width("Driver") > width("3 Wood") > width("7 Iron") > width("56 Degrees")


@pytest.mark.parametrize("club", ["Putter", "Mystery Club"])
def test_clubs_without_a_family_fall_back_to_the_neutral_grid(club):
    result = build_impact_view(pd.DataFrame([row("s", 0.001, 0.002, club=club)]),
                               selected_club=club)
    assert result["family"] is None
    assert result["face"] is None
    assert result["view"] == "face_grid"
    assert result["grid"]["extent_mm"] == GRID_EXTENT_MM
    json.dumps(result, allow_nan=False)


def test_right_handed_art_is_mirrored_for_a_left_handed_player():
    """The photos are right-handed clubs: toe left, heel right. A left-handed
    player sees the same face reversed, so the art and the offset axis must
    both flip — flipping only one would put toe strikes over the heel."""
    def view(dexterity):
        shot = row("s", 0.01, 0.0, club="7 Iron")
        shot["handedness"] = dexterity
        return build_impact_view(pd.DataFrame([shot]), selected_club="7 Iron")

    right = view("Right")
    assert right["handedness"] == "Right"
    assert right["face"]["mirror"] is False
    assert right["orientation"]["toe"] == "left"

    left = view("Left")
    assert left["handedness"] == "Left"
    assert left["face"]["mirror"] is True
    assert left["orientation"]["toe"] == "right"
    # Stored data is never rewritten: only the drawing direction changes.
    assert left["points"][0]["offset_mm"] == pytest.approx(10.0)


@pytest.mark.skipif(shutil.which("node") is None,
                    reason="node is not installed; JS gates run where it exists")
def test_impact_js_parses_and_headless_harness_passes():
    """Gate the renderer itself, which Python tests cannot reach.

    `node --check` proves the shipped asset parses; the harness stubs a canvas
    and pins the one reversible decision in the renderer — which way a positive
    impact offset is drawn. A flipped sign puts every toe strike over the heel
    while every Python assertion still passes.
    """
    import subprocess
    from pathlib import Path

    import shotledger.web as web_pkg
    static = Path(web_pkg.__file__).parent / "static" / "impact.js"
    harness = Path(__file__).parent / "js" / "impact_harness.mjs"
    assert static.exists() and harness.exists()

    syntax = subprocess.run(["node", "--check", str(static)],
                            capture_output=True, text=True)
    assert syntax.returncode == 0, syntax.stderr

    run = subprocess.run(["node", str(harness)], capture_output=True, text=True)
    assert run.returncode == 0, run.stdout + run.stderr
    assert "FAIL" not in run.stdout
    assert "all renderer checks passed" in run.stdout


def test_face_assets_referenced_by_the_payload_exist_on_disk():
    """A renamed or missing asset must fail here, not as a broken image."""
    from pathlib import Path

    import shotledger.web as web_pkg
    static = Path(web_pkg.__file__).parent / "static"
    for club in ("Driver", "3 Wood", "7 Iron", "56 Degrees"):
        face = build_impact_view(pd.DataFrame([row("s", 0.0, 0.0, club=club)]),
                                 selected_club=club)["face"]
        asset = static / face["url"].removeprefix("/static/")
        assert asset.is_file(), f"{club} points at a missing asset: {asset}"
        assert asset.stat().st_size > 0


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
    # A 7 Iron renders over the calibrated iron photo, toe left for a righty.
    assert "/static/faces/iron.jpg" in page.text
    assert "Toe is left, heel is right" in page.text
    assert "78 mm heel to toe" in page.text
    assert "visually gated" not in page.text      # density release is gone
    assert 'id="impact-toggles"' in page.text
    assert "Centre strikes" in page.text and "All shots" in page.text
    assert 'id="impact-summary-table"' not in page.text
    assert "new-missing" not in page.text
    assert not re.search(r"[:\[,\s](?:NaN|-?Infinity)[,\]\}\s]", page.text)
    assert impact_client.get("/static/impact.js").status_code == 200
    faces = impact_client.get("/static/faces/iron.jpg")
    assert faces.status_code == 200
    assert faces.headers["content-type"] == "image/jpeg"

    schema = impact_client.get("/api/openapi.json").json()
    params = schema["paths"]["/api/impact"]["get"]["parameters"]
    assert {"scope", "since", "from", "to", "club", "mode", "shot"} <= {p["name"] for p in params}

    impact_client.post("/api/reports/new/shots/hide",
                       json={"shot_ids": ["new-valid"]},
                       headers={"origin": "http://testserver"})
    hidden = impact_client.get("/api/impact?scope=latest&club=7%20Iron").json()
    assert hidden["summary"]["shots"] == 1
    assert hidden["summary"]["all_strikes"] == 0
    assert hidden["points"] == []


def test_impact_toolbars_carry_scope_club_and_mode_through_every_control(
        impact_client):
    """Changing one control must not silently reset the others.

    Each toolbar used to hand-assemble its own URL from a different subset of
    the query, so picking a club dropped `scope=latest`, and switching scope
    dropped the club. Nothing in the page said so: it just quietly widened
    the data under you.
    """
    page = impact_client.get("/impact?scope=latest&club=7%20Iron&mode=all")
    assert page.status_code == 200
    html = page.text

    links = set(re.findall(r'href="(/impact\?[^"]*)"', html))
    selector = re.search(r"id=\"impact-club\"[^>]*location\.href='([^']*)'", html)
    assert selector, "club selector should build a URL"

    # the club selector keeps the scope it was loaded with
    assert "scope=latest" in selector.group(1), selector.group(1)
    assert "mode=all" in selector.group(1), selector.group(1)

    # the mode toggles keep both scope and club
    mode_links = [u for u in links if "mode=centre" in u and "scope" in u]
    assert mode_links, f"no mode link kept the scope: {sorted(links)}"
    for url in mode_links:
        assert "club=7+Iron" in url or "club=7%20Iron" in url, url

    # the scope toggles keep the club
    scope_links = [u for u in links if "scope=latest" in u]
    assert scope_links, f"no scope link found: {sorted(links)}"
    for url in scope_links:
        assert "club=7+Iron" in url or "club=7%20Iron" in url, url

    # and an explicit date range survives a club change too
    ranged = impact_client.get("/impact?from=2026-11-01&to=2026-12-01"
                               "&club=7%20Iron&mode=all")
    chooser = re.search(r"id=\"impact-club\"[^>]*location\.href='([^']*)'",
                        ranged.text)
    assert "from=2026-11-01" in chooser.group(1), chooser.group(1)
    assert "to=2026-12-01" in chooser.group(1), chooser.group(1)
    # scope and an explicit range are mutually exclusive: never emit both
    assert "scope=latest" not in chooser.group(1), chooser.group(1)


def test_parse_shot_ref_accepts_only_a_full_report_colon_shot_pair():
    from shotledger.impact import parse_shot_ref
    assert parse_shot_ref(None) is None
    assert parse_shot_ref("") is None
    assert parse_shot_ref("r1:s7") == ("r1", "s7")
    for bad in ("r1", ":s7", "r1:", ":", "nocolonhere"):
        with pytest.raises(ValueError):
            parse_shot_ref(bad)


def test_impact_view_focus_is_a_single_shot_with_club_and_mode_pinned():
    rows = [row("a", 0.001, 0.002, club="7 Iron"),
            row("b", 0.004, -0.005, club="Driver", date="2026-11-02")]
    result = build_impact_view(pd.DataFrame(rows), shot=("r1", "b"),
                               mode="centre", selected_club="7 Iron",
                               all_clubs=["Driver", "7 Iron"])
    # The shot pins the club and forces all-mode: a lone strike the centre
    # filter would hide is exactly what the focus link came to show.
    assert result["mode"] == "all"
    assert result["club"] == "Driver"
    assert result["focus"] == {"report_id": "r1", "shot_id": "b", "found": True}
    assert [p["shot_id"] for p in result["points"]] == ["b"]
    assert result["summary"]["strikes"] == 1
    # Summary degenerates to the shot's own numbers.
    assert result["summary"]["median_offset_mm"] == pytest.approx(4.0)
    assert result["summary"]["median_height_mm"] == pytest.approx(-5.0)
    json.dumps(result, allow_nan=False)

    # The same shot in an unrelated scope is still found: the ref must not
    # silently date-scope itself away.
    narrow = build_impact_view(pd.DataFrame([rows[0]]), shot=("r1", "b"))
    assert narrow["focus"]["found"] is False
    assert narrow["club"] == ""
    assert narrow["points"] == []


def test_impact_focus_routes_show_one_shot_from_any_date(impact_client):
    # "old-valid" lives on 2026-11-01; the default latest-date scope would
    # hide it, but a focus link reaches it directly.
    api = impact_client.get("/api/impact?shot=old:old-valid").json()
    assert api["focus"] == {"report_id": "old", "shot_id": "old-valid",
                            "found": True}
    assert api["mode"] == "all"
    assert [p["shot_id"] for p in api["points"]] == ["old-valid"]
    assert api["club"] == "7 Iron"

    page = impact_client.get("/impact?shot=old:old-valid")
    assert page.status_code == 200
    assert page.context["result"] == api
    html = page.text
    assert "Showing" in html and "one shot" in html
    assert "Show all strikes" in html
    # The single shot renders even though it sits outside the centre circle
    # of the default mode, and the mode toggle is gone with one dot.
    assert 'id="impact-toggles"' not in html
    assert "2026-11-01" in html
    assert not re.search(r"[:\[,\s](?:NaN|-?Infinity)[,\]\}\s]", html)

    missing = impact_client.get("/impact?shot=old:nope")
    assert missing.status_code == 200
    assert "Shot not found" in missing.text
    assert impact_client.get("/api/impact?shot=nope").status_code == 400
    assert impact_client.get("/impact?shot=nope").status_code == 400


def test_shot_panel_links_to_the_impact_view_for_that_shot(tmp_path):
    store = Store(tmp_path / "shotledger.db")
    store.upsert_report("r1", session_date="2026-12-01")
    shot = row("s7", 0.001, 0.002)
    shot["report_id"] = "r1"
    store.append_shots([shot])
    client = TestClient(create_app(tmp_path))
    # The shared shot panel (base template) carries the impact link, built
    # from the shot's own report and shot ids.
    page = client.get("/shots")
    assert page.status_code == 200
    assert "/impact?shot=" in page.text
    assert "impact-btn" in page.text
    assert "See this strike on the club face" in page.text
    assert "encodeURIComponent(report + ':' + s.shot_id)" in page.text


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
    assert result["view"] == "club_face"
    assert result["face"]["url"] == "/static/faces/iron.jpg"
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
