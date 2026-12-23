import pytest
from fastapi.testclient import TestClient

from shotledger.api import create_app


@pytest.fixture
def client(tmp_path, archived_store):
    """The gapping views over the whole raw archive: 429 shots, all clubs."""
    archived_store(data_dir=tmp_path)
    return TestClient(create_app(tmp_path, ingest_fn=lambda *args, **kwargs: None))


def lane(body, club):
    return next(l for l in body["lanes"] if l["club"] == club)


def test_api_centre_lanes_oracle(client):
    """Centre-strike lane numbers measured on the raw archive (the same
    medians as the redesign plan's table; integrity-gated by tests/raw_archive)."""
    response = client.get("/api/gapping")
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "centre"
    assert body["centre_radius_mm"] == 16
    expected = {  # club: (centre-strike shots, median carry, all-shot median)
        "Driver": (32, 235.2, 226.6),
        "7 Iron": (82, 154.6, 153.4),
        "8 Iron": (30, 140.4, 135.5),
        "Pitching Wedge": (26, 123.3, 121.7),
        "50 Wedge": (36, 104.3, 101.3),
    }
    for club, (shots, median, all_median) in expected.items():
        l = lane(body, club)
        assert len(l["shot_ids"]) == shots, club
        assert l["median_carry_yd"] == pytest.approx(median, abs=0.05), club
        assert l["all"]["median_carry_yd"] == pytest.approx(all_median, abs=0.05), club
        assert l["low_carry_yd"] <= l["median_carry_yd"] <= l["high_carry_yd"]
    # Lanes run longest to shortest and every stored club gets one.
    assert [l["club"] for l in body["lanes"]] == body["clubs"]
    assert body["clubs"][0] == "Driver"
    assert body["clubs"][-1] == "60 Wedge"
    # Signed adjacent gaps come straight from the medians.
    assert lane(body, "8 Iron")["gap_to_longer_yd"] == pytest.approx(140.4 - 154.6, abs=0.1)
    assert lane(body, "7 Iron")["gap_to_shorter_yd"] == pytest.approx(154.6 - 140.4, abs=0.1)
    assert body["lanes"][0]["gap_to_longer_yd"] is None
    assert body["lanes"][-1]["gap_to_shorter_yd"] is None


def test_api_all_mode_and_club_selection(client):
    body = client.get("/api/gapping?mode=all").json()
    assert body["mode"] == "all"
    seven = lane(body, "7 Iron")
    # All-mode medians match the plan's all-shot column, and the lane carries
    # every finite carry — more shots than its centre-strike lane.
    assert seven["median_carry_yd"] == pytest.approx(153.4, abs=0.05)
    assert len(seven["shot_ids"]) == 94
    centre = lane(client.get("/api/gapping?mode=centre").json(), "7 Iron")
    assert len(centre["shot_ids"]) == 82

    body = client.get("/api/gapping?club=7%20Iron").json()
    assert body["selected_club"] == "7 Iron"
    assert [l["club"] for l in body["lanes"]] == ["7 Iron"]
    assert len(body["clubs"]) > 1  # full bag still known for the gap context
    assert body["lanes"][0]["gap_to_longer_yd"] is not None


def test_api_mode_validation(client):
    assert client.get("/api/gapping?mode=recent").status_code == 400
    assert client.get("/api/gapping?mode=all&scope=latest&from=2026-01-01").status_code == 400


def test_api_hidden_shots_stay_out(client):
    before = client.get("/api/gapping").json()
    seven = lane(before, "7 Iron")
    first = seven["shot_ids"][0]
    response = client.post(f"/api/reports/{first['report_id']}/shots/hide",
                           json={"shot_ids": [first["shot_id"]]},
                           headers={"origin": "http://testserver"})
    assert response.status_code == 200
    after = client.get("/api/gapping").json()
    after_seven = lane(after, "7 Iron")
    assert len(after_seven["shot_ids"]) == len(seven["shot_ids"]) - 1
    assert first["shot_id"] not in {s["shot_id"] for s in after_seven["shot_ids"]}


def test_page_lanes_toggle_and_no_audit_language(client):
    response = client.get("/")
    assert response.status_code == 200
    page = response.text
    main = page.split("<main>")[1].split("</main>")[0]  # page body, not shared chrome
    for text in ("What good contact normally produces", "Centre strikes",
                 "All shots", "gapping-fig"):
        assert text in main
    # Chart code and the shot-panel wiring live in the page's script block
    # (rendered outside <main>, with the other Plotly blocks).
    assert "Plotly.newPlot" in page
    assert "openShotPanel" in page
    assert "gapping-fig" in page
    # The gapping panel carries no audit-era language.
    panel = main.split("What good contact normally produces")[1].split("</div>")[0]
    for text in ("missing impact", "Impact unknown", "excluded", "finite",
                 "qualification", "reviewable", "provisional", "Period"):
        assert text.lower() not in panel.lower(), text


def test_page_club_filter_narrows_lanes_with_gap_context(client):
    response = client.get("/?club=7%20Iron&mode=all")
    assert response.status_code == 200
    assert "7 Iron" in response.text
    assert '"selected_club": "7 Iron"' in response.text
    assert "gappingLanes" in response.text


def test_page_empty_scope_and_openapi(client):
    response = client.get("/?from=2020-01-01&to=2020-01-02")
    assert response.status_code == 200
    # Empty scope: no gapping figure is rendered at all.
    assert "gapping-fig" not in response.text
    assert "gappingLanes" not in response.text
    schema = client.get("/api/openapi.json").json()
    assert "/api/gapping" in schema["paths"]
    parameters = {p["name"] for p in schema["paths"]["/api/gapping"]["get"]["parameters"]}
    assert {"scope", "from", "to", "club", "mode"} <= parameters
