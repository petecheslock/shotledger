"""The strike-based Dispersion redesign over the whole raw archive.

The page answers two questions — where shots finish, and how well-struck
shots differ — using the 16 mm centre-strike definition shared with Gapping
and Impact.  These tests pin the archive-backed numbers of both modes and
the comparison view, and keep the audit-era language off the primary page.
"""

import json

import pytest
from fastapi.testclient import TestClient

from shotledger.api import create_app


@pytest.fixture
def client(tmp_path, archived_store):
    """The dispersion views over the whole raw archive: 429 shots, all clubs."""
    archived_store(data_dir=tmp_path)
    return TestClient(create_app(tmp_path, ingest_fn=lambda *args, **kwargs: None))


def landing_payload(page):
    start = page.index('renderClubToggles("landing-fig"')
    return json.loads(page[start:page.index("});", start) + 1].split(",", 3)[3])


def dots_for(payload, club):
    return next(t for t in payload["figure"]["data"]
                if t["name"] == club and t.get("customdata"))


# --- landing map, both modes ------------------------------------------------

def test_all_mode_is_the_default_and_plots_every_measured_shot(client):
    page = client.get("/dispersion").text
    payload = landing_payload(page)
    assert payload["mode"] == "all" and payload["zones"] == "68"
    assert payload["clubs"][0] == "Driver" and payload["default"] == "Driver"
    api = {row["club"]: row for row in
           client.get("/api/dispersion/aim").json()}  # aim rows count pairs too
    seven = dots_for(payload, "7 Iron")
    # the API's dispersion row knows the finite side/carry counts of the same
    # scope; the map can show no more than the smaller of the two
    stats = {row["club"]: row for row in client.get("/api/dispersion").json()}
    assert len(seven["x"]) <= min(stats["7 Iron"]["side_shots"],
                                  stats["7 Iron"]["carry_shots"])
    assert len(seven["x"]) > 80  # the archive's real 7-iron pattern
    assert api["7 Iron"]["shots"] >= len(seven["x"])


def test_centre_mode_scopes_the_map_to_the_shared_16mm_definition(client):
    centre = landing_payload(client.get("/dispersion?mode=centre").text)
    allp = landing_payload(client.get("/dispersion?mode=all").text)
    assert centre["mode"] == "centre" and centre["centre_radius_mm"] == 16
    assert centre["default"] == allp["default"] == "Driver"
    # Driver: the gapping oracle counts 32 centre strikes over the archive
    gapping = {lane["club"]: len(lane["shot_ids"])
               for lane in client.get("/api/gapping").json()["lanes"]}
    driver = dots_for(centre, "Driver")
    assert len(driver["x"]) == gapping["Driver"] == 32
    assert len(driver["x"]) < len(dots_for(allp, "Driver")["x"])
    # every club in centre mode is a club with centre strikes, and no
    # pattern can grow past its all-shots twin
    assert set(centre["clubs"]) <= set(allp["clubs"])
    for club in centre["clubs"]:
        assert len(dots_for(centre, club)["x"]) <= len(dots_for(allp, club)["x"])
    # clubs whose whole scoped pattern is centre strikes legitimately match
    assert any(len(dots_for(centre, c)["x"]) == len(dots_for(allp, c)["x"])
               for c in centre["clubs"])


def test_centre_mode_ships_hidden_all_shot_context(client):
    payload = landing_payload(client.get("/dispersion?mode=centre").text)
    club = payload["default"]
    context = [t for t in payload["figure"]["data"]
               if t["name"] == f"{club} all shots"]
    scatter, middle = sorted(context, key=lambda t: -len(t["x"]))
    assert scatter["visible"] is False and middle["visible"] is False
    allp = landing_payload(client.get("/dispersion?mode=all").text)
    assert len(scatter["x"]) == len(dots_for(allp, club)["x"])
    # context follows the club chips: same legendgroup as the pattern
    assert scatter["legendgroup"] == club == middle["legendgroup"]


# --- comparison view ----------------------------------------------------------

def comparison_payload(page):
    call = page.index('renderFig("compare-fig"',
                      page.index('renderClubToggles("landing-fig"'))
    tail = page[call:]
    return json.loads(tail[:tail.index("});") + 1].split(",", 1)[1])


def comparison_view(client, query="/dispersion?mode=centre"):
    """The full server view: the summary cards' context plus the figure that
    the page embeds in `renderFig("compare-fig", …)`."""
    response = client.get(query)
    assert response.status_code == 200
    view = response.context["comparison"]
    assert view["figure"] == comparison_payload(response.text)
    return view


def test_comparison_overlay_and_cards_for_default_club(client):
    page = client.get("/dispersion?mode=centre").text
    assert "All shots vs centre strikes — Driver" in page
    summary = comparison_view(client)["summary"]
    assert summary["club"] == "Driver"
    # the gapping oracle's medians for the Driver, from the same archive
    assert summary["centre_median_carry_yd"] == pytest.approx(235.2, abs=0.05)
    assert summary["all_median_carry_yd"] == pytest.approx(226.6, abs=0.05)
    assert summary["median_carry_diff_yd"] == pytest.approx(8.6, abs=0.1)
    assert summary["centre_shots"] == 32
    payload = comparison_payload(page)
    names = [t["name"] for t in payload["data"]]
    assert "All shots" in names and "Centre strikes" in names
    all_trace = next(t for t in payload["data"] if t["name"] == "All shots")
    centre_trace = next(t for t in payload["data"] if t["name"] == "Centre strikes")
    assert len(centre_trace["x"]) == 32 < len(all_trace["x"])
    # dots open the shared shot card
    assert all_trace["customdata"][0][0] and all_trace["customdata"][0][1]


def test_comparison_follows_the_compare_club_and_scope(client):
    page = client.get("/dispersion?mode=centre&compare=7%20Iron").text
    assert "All shots vs centre strikes — 7 Iron" in page
    summary = comparison_view(client, "/dispersion?mode=centre&compare=7%20Iron")["summary"]
    assert summary["club"] == "7 Iron"
    assert summary["centre_median_carry_yd"] == pytest.approx(154.6, abs=0.05)
    assert summary["all_median_carry_yd"] == pytest.approx(153.4, abs=0.05)
    # a narrower date scope changes the picture but never breaks it
    scoped = comparison_view(client,
                             "/dispersion?mode=centre&compare=7%20Iron&from=2026-01-01")
    scoped_summary = scoped["summary"]
    assert scoped_summary["club"] == "7 Iron"
    assert scoped_summary["all_shots"] <= summary["all_shots"]


def test_comparison_links_keep_mode_and_survive_sparse_clubs(client):
    page = client.get("/dispersion?mode=centre").text
    assert "compare=7%20Iron" in page
    # a club whose shots all miss the centre has no comparison to draw; the
    # page still renders its map and simply omits the panel
    sparse = client.get("/dispersion?mode=centre&compare=60%20Wedge")
    assert sparse.status_code == 200


# --- primary-view language ----------------------------------------------------

def test_primary_view_carries_no_audit_language(client):
    for path in ("/dispersion", "/dispersion?mode=centre"):
        main = client.get(path).text.split("<main>")[1].split("</main>")[0]
        low = main.lower()
        for text in ("excluded", "finite", "robust", "qualification",
                     "missing impact", "shots_used", "observations",
                     "audit", "sigma (sigma", "% of carry"):
            assert text not in low, f"{path}: audit-era text {text!r}"
        # what the page must offer instead
        for text in ("All shots", "Centre strikes",
                     "Where your shots actually land"):
            assert text in main, f"{path}: missing {text!r}"


def test_centre_mode_page_states_the_shared_definition(client):
    main = client.get("/dispersion?mode=centre").text.split("<main>")[1]
    assert "16 mm" in main
    assert "Gapping" in main and "Impact" in main


def test_zone_pref_still_controls_the_circles(client):
    client.post("/prefs", json={"dispersion_zones": "95"},
                headers={"origin": "http://testserver"})
    payload = landing_payload(client.get("/dispersion").text)
    assert payload["zones"] == "95"
    circles = [t for t in payload["figure"]["data"] if t.get("meta", {}).get("zone")]
    visible = {t["meta"]["zone"]: t.get("visible") for t in circles
               if t["legendgroup"] == payload["default"]}
    assert visible["95"] is True
    assert visible.get("68", "legendonly") == "legendonly"
