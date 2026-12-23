import json

import pytest
from fastapi.testclient import TestClient

from shotledger.api import create_app
from shotledger.store import Store
from shotledger.ingest import ingest
from conftest import REPORT_ID, SHARE_URL


def make_ok_post(payload):
    def post(url, json=None, timeout=None, headers=None):
        class Resp:
            status_code = 200
            def raise_for_status(self):
                pass
            def json(self):
                return payload
        return Resp()
    return post


@pytest.fixture
def empty_client(tmp_path):
    app = create_app(data_dir=tmp_path, ingest_fn=lambda url, **kw: None)
    return TestClient(app)


@pytest.fixture
def loaded_client(tmp_path_factory, archived_store):
    # Dashboard over the whole raw archive: 23 reports, 429 shots, 21 dates —
    # the pages must render the real history, not one tidy session.
    # (tmp_path_factory: a test may also ask for primary_only_client, and both
    # must get their own isolated data dir built over the same archive.)
    tmp_path = tmp_path_factory.mktemp("loaded")
    archived_store(data_dir=tmp_path)

    def ingest_fn(url, **kwargs):
        payload = json.loads((tmp_path / "raw" / f"{REPORT_ID}.json").read_text())
        return ingest(url, data_dir=tmp_path, api_url="http://mock.local/getreport",
                      post=make_ok_post(payload))
    app = create_app(data_dir=tmp_path, ingest_fn=ingest_fn)
    return TestClient(app)


@pytest.fixture
def primary_only_client(tmp_path_factory, archived_store):
    # The single 40-shot primary session on its own, for exact-count views.
    tmp_path = tmp_path_factory.mktemp("primary-only")
    archived_store(data_dir=tmp_path, handles=("primary_report",))

    def ingest_fn(url, **kwargs):
        payload = json.loads((tmp_path / "raw" / f"{REPORT_ID}.json").read_text())
        return ingest(url, data_dir=tmp_path, api_url="http://mock.local/getreport",
                      post=make_ok_post(payload))
    app = create_app(data_dir=tmp_path, ingest_fn=ingest_fn)
    c = TestClient(app)
    c.post("/api/reports", json={"url": SHARE_URL}, headers={"origin": "http://testserver"})
    return c


def test_overview_guides_when_empty(empty_client):
    resp = empty_client.get("/")
    assert resp.status_code == 200
    assert "scrape" in resp.text.lower()


def test_overview_shows_clubs_and_charts(loaded_client):
    resp = loaded_client.get("/")
    assert resp.status_code == 200
    for club in ("7 Iron", "8 Iron", "Pitching Wedge", "50 Wedge"):
        assert club in resp.text
    assert "plotly" in resp.text.lower()  # chart figures embedded
    assert "plotly-data" in resp.text or "Plotly.newPlot" in resp.text


def test_club_page(loaded_client):
    resp = loaded_client.get("/club/7 Iron")
    assert resp.status_code == 200
    assert "156.7" in resp.text  # avg carry from the fixture
    assert "Trimmed mean side (Middle 60, yd)" in resp.text
    assert "Mean side (all measured)" in resp.text
    assert "Fixture Golf Club" in resp.text or "2026-12-01" in resp.text


def test_club_page_unknown_club_404(loaded_client):
    assert loaded_client.get("/club/3 Wood").status_code == 200  # real archive club
    assert loaded_client.get("/club/2 Iron").status_code == 404  # never hit one


def test_middle_60_is_distinct_from_dispersion_everywhere(loaded_client):
    explanation = "removing the shortest and longest 20%"
    for path in ("/", "/club/7 Iron", f"/report/{REPORT_ID}"):
        text = loaded_client.get(path).text
        assert "Typical carry (Middle 60)" in text
        assert explanation in text
    # The dispersion page no longer carries the σ/robust glossary at all:
    # the redesign removed its statistic tables, and a page may not
    # reinterpret Typical carry as a dispersion band.
    dispersion = loaded_client.get("/dispersion").text
    assert "Middle 60" not in dispersion
    assert "robust" not in dispersion.lower()


def test_trends_page(loaded_client):
    resp = loaded_client.get("/trends")
    assert resp.status_code == 200
    assert "carry" in resp.text.lower()


def test_shots_page_and_filters(loaded_client):
    resp = loaded_client.get("/shots")
    assert resp.status_code == 200
    assert "118.48" in resp.text  # the primary report's first PW carry, as displayed
    filtered = loaded_client.get("/shots?club=7 Iron")
    assert filtered.status_code == 200
    assert filtered.text.count("7 Iron") >= 94  # every 7-iron of the real archive


def test_shots_page_lists_every_shot_of_one_session(primary_only_client):
    resp = primary_only_client.get("/shots")
    assert resp.status_code == 200
    assert resp.text.count('class="shot-row"') == 40


def test_shots_page_column_picker(loaded_client):
    resp = loaded_client.get("/shots")
    assert resp.status_code == 200
    # Club path is an extra: not in the default table, but offered in the picker
    assert ">Club path (°)<" not in resp.text
    assert "columns-toggle" in resp.text
    assert 'value="club_path"' in resp.text
    assert "Save" in resp.text


def test_shots_page_extra_column_selected(loaded_client):
    resp = loaded_client.get("/shots?cols=club_path,face_angle,carry_yd")
    assert resp.status_code == 200
    assert ">Club path (°)<" in resp.text
    assert ">Face angle (°)<" in resp.text
    assert ">Carry (yd)<" in resp.text
    # an unselected extra stays out
    assert ">Spin axis (°)<" not in resp.text


def test_shots_page_remembers_saved_columns(loaded_client):
    saved = loaded_client.get("/prefs")
    assert saved.status_code == 200 and saved.json() == {}  # empty by default
    resp = loaded_client.post("/prefs", json={"shot_columns": ["club_path", "carry_yd"]},
                              headers={"origin": "http://testserver"})
    assert resp.status_code == 200
    page = loaded_client.get("/shots")
    assert ">Club path (°)<" in page.text
    # picker reflects the saved selection
    assert 'value="club_path" checked' in page.text
    # and an unsaved extra stays out
    assert ">Spin axis (°)<" not in page.text


def test_dispersion_zones_pref_roundtrip(loaded_client):
    prefix = 'renderFairway("fairway-fig", "fairway-clubs", "fairway-zones", '

    def hidden_traces(html):
        start = html.index(prefix) + len(prefix)
        payload = json.loads(html[start:html.index("});", start) + 1])
        return [t["name"] for t in payload["figure"]["data"]
                if t.get("visible") == "legendonly"]

    # default: the 95% set ships hidden, one trace per club in scope. The
    # scope's clubs come from the archive, whatever report set is loaded.
    client = loaded_client
    clubs = {row["club"] for row in client.get("/api/stats").json()}
    assert clubs >= {"50 Wedge", "7 Iron", "8 Iron", "Pitching Wedge"}
    assert sorted(hidden_traces(client.get("/").text)) == sorted(
        f"{club} 2σ" for club in clubs)
    resp = client.post("/prefs", json={"dispersion_zones": "both"},
                       headers={"origin": "http://testserver"})
    assert resp.status_code == 200 and resp.json()["dispersion_zones"] == "both"
    assert hidden_traces(client.get("/").text) == []
    bad = client.post("/prefs", json={"dispersion_zones": "fifty"},
                      headers={"origin": "http://testserver"})
    assert bad.status_code == 422


def test_shots_csv_export(loaded_client, primary_only_client):
    resp = loaded_client.get("/shots.csv")
    assert resp.status_code == 200
    assert "text/csv" in resp.headers["content-type"]
    assert resp.text.count("\n") == 430  # header + all 429 archive shots
    single = primary_only_client.get("/shots.csv")
    assert single.text.count("\n") == 41  # header + the 40 shots of one session


def test_scrape_page(loaded_client):
    resp = loaded_client.get("/scrape")
    assert resp.status_code == 200
    assert "<textarea" in resp.text


def test_report_page_for_session(primary_only_client):
    resp = primary_only_client.get(f"/report/{REPORT_ID}")
    assert resp.status_code == 200
    assert "40" in resp.text


def test_carry_pages_share_finite_summary_and_explain_sparse_bands(loaded_client):
    for path in ("/", f"/report/{REPORT_ID}"):
        resp = loaded_client.get(path)
        assert resp.status_code == 200
        assert "Dots show every finite carry" in resp.text
        assert "p20–p80 band appears" in resp.text
        assert "p20–p80 carry" in resp.text
        assert "Longest is the maximum finite carry" in resp.text
        assert "Longest carry" in resp.text
        assert "Likely range" in resp.text        # outlier-trimmed gapping band
        assert "ends of the band half your shots land in" in resp.text
        assert "Finite carries</th>" not in resp.text
        assert 'class="club-stats-table"' in resp.text
        assert "Mean carry</th>" not in resp.text
        assert "Median carry</th>" not in resp.text
        assert "Carry range" not in resp.text
        assert "Mean side" not in resp.text
        assert "Side σ" not in resp.text
        table_body = resp.text.split('<tbody>', 1)[1].split('</tbody>', 1)[0]
        assert "<br>" not in table_body  # one single-line row per club
        assert '"7 Iron (' in resp.text  # the club row, with its scoped shot count
        assert "7 Iron Typical carry" in resp.text
        assert "7 Iron p20–p80" not in resp.text
        assert 'getElementById("distance-fig").on("plotly_click"' in resp.text
        assert "openShotPanel(point.customdata[0], point.customdata[1])" in resp.text


def test_dispersion_page(loaded_client):
    resp = loaded_client.get("/dispersion")
    assert resp.status_code == 200
    for club in ("7 Iron", "Pitching Wedge"):
        assert club in resp.text
    # one landing map, one club at a time, with the shared strike toggle
    assert "Where your shots actually land" in resp.text
    assert 'id="landing-fig"' in resp.text
    assert "Centre strikes" in resp.text and "All shots" in resp.text
    assert "renderFig" in resp.text
    # the audit-era statistic tables are gone from the primary view: no
    # robust/raw columns, no glossary, no measured-count bookkeeping
    main = resp.text.split("<main>")[1].split("</main>")[0]
    for text in ("Robust", "Measured carry / side", "Typical miss",
                 "quick glossary", "shots_used_robust", "excluded", "finite"):
        assert text.lower() not in main.lower(), text
    # Duplicated time-series panels have moved to Trends; the pointer stays.
    assert "Changes over practice time" in resp.text
    assert "Observed spread by practice period" not in resp.text
    assert "rolling-fig" not in resp.text
    trends = loaded_client.get("/trends").text
    assert "Pooled rolling spread by calendar date" in trends
    assert "Compare explicit date ranges" in trends


def test_dispersion_page_centre_mode_lands_on_centre_strikes(loaded_client):
    """The primary toggle filters the map itself: centre-strike mode ships a
    smaller pattern that is pinned to the centre strikes' own average carry,
    and keeps the all-shot pattern as faint hidden context."""
    all_shots = loaded_client.get("/dispersion?mode=all").text
    centre = loaded_client.get("/dispersion?mode=centre").text
    assert 'href="/dispersion?mode=centre"' in all_shots
    assert "Centre strikes only" in centre

    def dots(page):
        start = page.index('renderClubToggles("landing-fig"')
        payload = json.loads(page[start:page.index("});", start) + 1].split(",", 3)[3])
        shots = {t["name"]: len(t["x"]) for t in payload["figure"]["data"]
                 if t.get("mode") == "markers" and t.get("customdata")}
        return payload, shots

    all_payload, all_dots = dots(all_shots)
    centre_payload, centre_dots = dots(centre)
    assert all_payload["mode"] == "all" and centre_payload["mode"] == "centre"
    assert centre_payload["default"] == all_payload["default"]
    club = centre_payload["default"]
    assert 0 < centre_dots[club] < all_dots[club]
    # the faint all-shot context rides along, hidden until its club is picked:
    # one scatter of exactly the all-mode pattern, plus the all-shots middle
    context = [t for t in centre_payload["figure"]["data"]
               if t["name"] == f"{club} all shots"]
    assert context and all(t["visible"] is False for t in context)
    scatter, middle = sorted(context, key=lambda t: -len(t["x"]))
    assert len(scatter["x"]) == all_dots[club] and len(middle["x"]) == 1
    assert all(t["legendgroup"] == club for t in context)  # follows club chips
    # the shared 16 mm definition is stated, not a per-page statistic
    assert centre_payload["centre_radius_mm"] == 16
    # and the comparison view pairs both patterns for one club
    assert "All shots vs centre strikes" in centre
    call = centre.index('renderFig("compare-fig"',
                       centre.index('renderClubToggles("landing-fig"'))
    comparison = centre[call:]
    compare_payload = json.loads(comparison[:comparison.index("});") + 1]
                                 .split(",", 1)[1])
    names = [t["name"] for t in compare_payload["data"]]
    assert "All shots" in names and "Centre strikes" in names


def test_dispersion_page_mode_validation(loaded_client):
    assert loaded_client.get("/dispersion?mode=recent").status_code == 400


def test_dispersion_centre_mode_compares_another_club(loaded_client):
    resp = loaded_client.get("/dispersion?mode=centre&compare=7%20Iron")
    assert resp.status_code == 200
    assert "All shots vs centre strikes — 7 Iron" in resp.text


def test_overview_shows_fairway_club_toggles(loaded_client):
    resp = loaded_client.get("/")
    assert resp.status_code == 200
    assert 'renderFairway("fairway-fig", "fairway-clubs", "fairway-zones",' in resp.text
    assert '"7 Iron"' in resp.text          # the clubs list handed to JS
    assert 'data-club="7 Iron"' in resp.text  # and its clickable chip
    assert "25 yd wide" in resp.text


def test_fairway_call_runs_after_function_definition(loaded_client):
    """Regression: the call once rendered in the content block, before base's
    renderer definition, throwing ReferenceError and leaving the panel empty."""
    for path in ("/", f"/report/{REPORT_ID}"):
        text = loaded_client.get(path).text
        call = text.find('renderFairway("fairway-fig"')
        definition = text.index("function renderClubToggles(")
        assert 0 <= definition < call, f"{path}: renderFairway called before defined"


def test_dispersion_landing_call_runs_after_function_definition(loaded_client):
    text = loaded_client.get("/dispersion").text
    call = text.find('renderClubToggles("landing-fig"')
    definition = text.index("function renderClubToggles(")
    assert 0 <= definition < call, "/dispersion: landing map called before defined"


def test_report_page_shows_fairway_club_toggles(loaded_client):
    resp = loaded_client.get(f"/report/{REPORT_ID}")
    assert resp.status_code == 200
    assert 'renderFairway("fairway-fig", "fairway-clubs", "fairway-zones",' in resp.text


def test_dispersion_landing_map_matches_the_api(loaded_client):
    """The page's mode toggle and the API's are the same scoped filter:
    `mode=centre` drops exactly the same number of shots on both paths."""
    all_rows = loaded_client.get("/api/dispersion").json()
    centre_rows = loaded_client.get("/api/dispersion?mode=centre").json()
    all_shots = {row["club"]: row["shots"] for row in all_rows}
    centre_shots = {row["club"]: row["shots"] for row in centre_rows}
    assert centre_shots.keys() <= all_shots.keys()
    assert any(centre_shots[c] < all_shots[c] for c in centre_shots)

    page = loaded_client.get("/dispersion").text
    start = page.index('renderClubToggles("landing-fig"')
    payload = json.loads(page[start:page.index("});", start) + 1].split(",", 3)[3])
    dots = next(t for t in payload["figure"]["data"]
                if t["name"] == payload["default"] and t.get("customdata"))
    assert dots["x"], "the default club must plot its landing pattern"
    centre_page = loaded_client.get("/dispersion?mode=centre").text
    cstart = centre_page.index('renderClubToggles("landing-fig"')
    centre_payload = json.loads(centre_page[cstart:centre_page.index("});", cstart) + 1]
                                .split(",", 3)[3])
    centre_dots = next(t for t in centre_payload["figure"]["data"]
                       if t["name"] == centre_payload["default"] and t.get("customdata"))
    assert len(centre_dots["x"]) <= len(dots["x"])
    assert "centre strikes" in centre_page.lower()


# ---------------------------------------------------------------------------
# report page: manage shots panel
# ---------------------------------------------------------------------------

def test_report_manage_panel_lists_shots(primary_only_client):
    loaded_client = primary_only_client
    resp = loaded_client.get(f"/report/{REPORT_ID}")
    assert resp.status_code == 200
    assert "Manage shots" in resp.text
    assert 'id="shot-table"' in resp.text
    assert resp.text.count('class="shot-pick"') == 40
    assert "Hide selected" in resp.text


def test_report_manage_panel_hidden_section(primary_only_client):
    loaded_client = primary_only_client
    shots = loaded_client.get("/api/shots").json()
    ids = sorted(s["shot_id"] for s in shots)[:2]
    loaded_client.post(f"/api/reports/{REPORT_ID}/shots/hide",
                       json={"shot_ids": ids}, headers={"origin": "http://testserver"})
    resp = loaded_client.get(f"/report/{REPORT_ID}")
    assert "Hidden (2)" in resp.text
    assert 'id="hidden-table"' in resp.text
    assert resp.text.count('class="unhide-one"') == 2
    # visible list shrank accordingly
    assert resp.text.count('class="shot-pick"') == 38


def test_report_page_empty_when_no_shots_and_no_tombstones(empty_client):
    resp = empty_client.get("/report/nope")
    assert resp.status_code == 404


def test_shot_panel_metric_customization_shipped(loaded_client):
    """The sidebar's Customize affordance and its localStorage persistence are
    part of every page (the JS lives in the base template)."""
    resp = loaded_client.get("/")
    assert resp.status_code == 200
    for needle in ("Customize", "renderShotPanel", "shotPanelMetrics", "localStorage"):
        assert needle in resp.text, needle


def test_shot_panel_metric_display_rules_shipped(loaded_client):
    """Rounding + mm conversion rules ride on every page with the sidebar JS."""
    resp = loaded_client.get("/")
    for needle in ("METRIC_DISPLAY", "formatMetric", "impact_height:  { dp: 0, scale: 1000 }"):
        assert needle in resp.text, needle


def test_shot_panel_default_metric_set(loaded_client):
    """The out-of-the-box sidebar metrics, in order — every key must exist in
    the column catalog, and the impact pair must be the mm-labelled ones."""
    import re
    from shotledger.columns import LABELS
    resp = loaded_client.get("/")
    block = re.search(r"const DEFAULT_METRICS = \[([\s\S]*?)\];", resp.text)
    assert block, "DEFAULT_METRICS not shipped"
    keys = re.findall(r'"([^"]+)"', block.group(1))
    assert keys == ["carry_yd", "total_yd", "carry_side_yd", "club_speed_mph",
                    "ball_speed_mph", "spin_rate_rpm", "face_angle", "club_path",
                    "face_to_path", "smash_factor", "impact_height", "impact_offset"]
    assert all(k in LABELS for k in keys), "unknown metric key silently drops out"


def test_pages_accept_range_params(loaded_client):
    for path in ("/", "/trends", "/shots", "/dispersion"):
        resp = loaded_client.get(f"{path}?from=2026-01-01&to=2026-12-31")
        assert resp.status_code == 200, path
        assert 'name="from" value="2026-01-01"' in resp.text
        assert 'name="to" value="2026-12-31"' in resp.text
        assert "last 3 mo" in resp.text and "last 12 mo" in resp.text


def test_pages_reject_reversed_ranges(loaded_client):
    for path in ("/", "/trends", "/shots", "/dispersion", "/shots.csv"):
        resp = loaded_client.get(f"{path}?from=2026-12-31&to=2026-01-01")
        assert resp.status_code == 400, path
        assert "reversed" in resp.json()["detail"]


def test_pages_preserve_legacy_since_in_filters_and_csv(loaded_client):
    resp = loaded_client.get("/shots?since=2026-01-01")
    assert resp.status_code == 200
    assert 'type="hidden" name="since" value="2026-01-01"' in resp.text
    assert "&since=2026-01-01" in resp.text


def test_scope_links_carry_the_range(loaded_client):
    resp = loaded_client.get("/?from=2020-01-01&to=2020-12-31")  # nothing in range
    assert resp.status_code == 200 and "No shots match this scope" in resp.text
    resp = loaded_client.get("/?from=2026-11-01&to=2026-12-31")  # recent sessions in range
    assert "scope=all&from=2026-11-01&to=2026-12-31" in resp.text
    assert "scope=latest&from=2026-11-01&to=2026-12-31" not in resp.text
    resp = loaded_client.get("/dispersion?from=2026-11-01")
    assert "scope=all&from=2026-11-01" in resp.text


def test_scope_links_preserve_club_without_combining_latest_and_range(loaded_client):
    resp = loaded_client.get("/?club=7%20Iron")
    assert "scope=latest&amp;club=7%20Iron" in resp.text or "scope=latest&club=7%20Iron" in resp.text
    ranged = loaded_client.get("/?club=7%20Iron&from=2026-01-01")
    assert "scope=all&amp;from=2026-01-01&amp;club=7%20Iron" in ranged.text or "scope=all&from=2026-01-01&club=7%20Iron" in ranged.text
    assert "scope=latest&from=" not in ranged.text and "scope=latest&amp;from=" not in ranged.text


def test_footer_shows_version_and_sha(loaded_client):
    from shotledger import __version__
    resp = loaded_client.get("/")
    assert f"ShotLedger v{__version__} ·" in resp.text
    assert "github.com/petecheslock/shotledger/commit/" in resp.text


def test_shots_rows_open_shot_sidebar(primary_only_client):
    resp = primary_only_client.get("/shots")
    assert resp.status_code == 200
    assert resp.text.count('class="shot-row"') == 40
    assert "openShotPanel(" in resp.text
    assert "Click a row to open" in resp.text


def test_display_shots_carry_ids_even_when_columns_deselected(loaded_client):
    # the sidebar needs (report_id, shot_id) per row even if neither is shown
    resp = loaded_client.get("/shots?cols=session_date,club,carry_yd")
    assert resp.status_code == 200
    from shotledger.web.pages import _display_shots
    from shotledger.store import Store
    store = Store(loaded_client.app.state.data_dir / "shotledger.db")
    rows = _display_shots(store.load_shots(), ["session_date", "club", "carry_yd"])
    assert rows and all(r["report_id"] and r["shot_id"] for r in rows)
    assert "<th>Report</th>" not in resp.text  # the columns really are deselected


def test_system_page_shows_identity_storage_health(loaded_client):
    resp = loaded_client.get("/system")
    assert resp.status_code == 200
    body = resp.text
    assert "Restart app" in body
    assert "Back up database now" in body
    assert "shotledger.db" in body          # db path shown
    assert "Database integrity" in body     # health section
    assert "Long-term archive" in body
    assert "429 shots" in body              # counts from the loaded archive
    assert "/api/system/restart" in body    # the wired button


def test_system_page_nav_link(loaded_client):
    assert '<a href="/system"' in loaded_client.get("/").text


def test_manage_shot_tables_round_like_sidebar(loaded_client):
    resp = loaded_client.get("/report/" + _first_report_id(loaded_client))
    assert resp.status_code == 200
    from shotledger.store import Store
    store = Store(loaded_client.app.state.data_dir / "shotledger.db")
    raw = store.load_shots()
    # find a value that WOULD render unrounded, proving the filter ran
    carry = float(raw["carry_yd"].iloc[0])
    assert carry != round(carry)
    assert str(int(round(carry))) in resp.text
    # every numeric cell in the manage tables must render as an integer or
    # x.yy; a bare key name (filter misapplied) must never appear as a value
    import re
    manage = (resp.text.split("Manage shots")[1]  # keys appear in the sidebar JS
              .split("<script>")[0])             # so cut the slice before it
    cells = re.findall(r"<td[^>]*>([^<]*)</td>", manage)
    metric_cells = [c for c in cells
                    if re.fullmatch(r"-?\d+(\.\d+)?", c.strip() or "x")]
    assert metric_cells, "no metric cells found at all"
    assert not [c for c in metric_cells if "." in c and len(c.split(".")[1]) > 2]
    assert "carry_yd" not in manage


def _first_report_id(client):
    import json
    reports = json.loads(client.get("/api/reports").content)
    return reports[0]["report_id"]


# --- JSON safety of embedded figure payloads -------------------------------
#
# Figures reach the browser as `renderFig("id", {{ fig | tojson }})`. Jinja
# writes NaN/Infinity as bare tokens there: valid JavaScript, invalid JSON.
# They render today but would break under JSON.parse or a
# `<script type="application/json">` block, so no page may emit them.

import re

_BAD_JSON_TOKEN = re.compile(r"[:\[,\s](NaN|-?Infinity)[,\]\}\s]")

PAGES = ["/", "/dispersion", "/trends", "/shots", "/links", "/system"]


@pytest.mark.parametrize("path", PAGES)
def test_pages_embed_no_nan_or_infinity_when_empty(empty_client, path):
    resp = empty_client.get(path)
    assert resp.status_code == 200
    found = _BAD_JSON_TOKEN.findall(resp.text)
    assert not found, f"{path} embedded invalid JSON tokens: {set(found)}"


@pytest.mark.parametrize("path", PAGES)
def test_pages_embed_no_nan_or_infinity_with_data(loaded_client, path):
    resp = loaded_client.get(path)
    assert resp.status_code == 200
    found = _BAD_JSON_TOKEN.findall(resp.text)
    assert not found, f"{path} embedded invalid JSON tokens: {set(found)}"


def test_report_page_embeds_no_nan_or_infinity(loaded_client):
    resp = loaded_client.get(f"/report/{REPORT_ID}")
    assert resp.status_code == 200
    found = _BAD_JSON_TOKEN.findall(resp.text)
    assert not found, f"report page embedded invalid JSON tokens: {set(found)}"


@pytest.fixture
def sparse_session_client(tmp_path):
    """A store whose history has a hole — the shape that produced the bug.

    A club with a one-shot session gets `lr_sigma_robust = None`, which
    `trend_lines` turned into a bare NaN in the dispersion page's inline
    figure. The shared 40-shot fixture is a single dense session and never
    reaches this path, so it cannot guard the regression on its own.
    """
    store = Store(tmp_path / "shotledger.db")
    rows = [
        {"club": "7 Iron", "session_date": "2026-11-01", "club_speed_mph": 90.0,
         "carry_yd": 150.0, "carry_side_yd": 2.0},
        {"club": "7 Iron", "session_date": "2026-11-01", "club_speed_mph": 90.0,
         "carry_yd": 155.0, "carry_side_yd": -3.0},
        # the lone shot that makes a robust sigma undefined
        {"club": "7 Iron", "session_date": "2026-11-08", "club_speed_mph": 90.0,
         "carry_yd": 152.0, "carry_side_yd": 1.0},
    ]
    for i, row in enumerate(rows):
        row.update(report_id="r1", shot_id=f"s{i}", shot_time=f"10:0{i}")
    store.upsert_report("r1", url="http://example.invalid/r1")
    store.append_shots(rows)
    app = create_app(data_dir=tmp_path, ingest_fn=lambda url, **kw: None)
    return TestClient(app)


@pytest.mark.parametrize("path", ["/dispersion", "/trends", "/"])
def test_sparse_history_embeds_no_nan_or_infinity(sparse_session_client, path):
    resp = sparse_session_client.get(path)
    assert resp.status_code == 200
    found = _BAD_JSON_TOKEN.findall(resp.text)
    assert not found, f"{path} embedded invalid JSON tokens: {set(found)}"


def test_overview_counts_and_club_drilldown_share_scope(sparse_session_client):
    client = sparse_session_client
    store = Store(client.app.state.data_dir / "shotledger.db")
    store.upsert_report("empty-report")
    assert client.get("/").context["headline"]["practice_dates"] == 2
    page = client.get("/?from=2026-11-08&to=2026-11-08")
    assert page.context["headline"]["practice_dates"] == page.context["headline"]["reports"] == 1
    assert '/club/7%20Iron?from=2026-11-08&amp;to=2026-11-08' in page.text
    for query in ("?scope=latest", "?since=2026-11-08", "?from=2026-11-08&to=2026-11-08"):
        detail = client.get("/club/7%20Iron" + query)
        assert detail.context["stat"]["shots"] == 1
        assert "2026-11-01" not in detail.text
    assert client.get("/club/7%20Iron?from=2026-11-08&to=2026-11-01").status_code == 400


def test_missing_measurements_keep_shot_and_render_dash_on_each_page(tmp_path):
    store = Store(tmp_path / 'shotledger.db')
    store.upsert_report('contact')
    store.append_shots([{'club': 'PW', 'session_date': '2026-12-01', 'report_id': 'contact',
                         'shot_id': 'one', 'club_speed_mph': 75.0,
                         'impact_height': 0.001, 'impact_offset': 0.0}])
    c = TestClient(create_app(tmp_path))
    for path in ('/', '/dispersion', '/trends', '/club/PW', '/report/contact', '/shots'):
        resp = c.get(path)
        assert resp.status_code == 200
        assert '>nan<' not in resp.text and '>None<' not in resp.text
        assert not _BAD_JSON_TOKEN.search(resp.text)
        if path in ('/', '/dispersion', '/report/contact'):
            assert 'No shots with both carry and side measurements' in resp.text
    assert c.get('/api/stats').json()[0]['shots'] == 1
    assert c.get('/api/stats').json()[0]['side_stdev'] is None
    shot = c.get('/shots?cols=impact_height,impact_offset').context['shots'][0]
    assert shot['impact_height'] == 1 and shot['impact_offset'] == 0  # mm, not rounded metres


def test_shots_list_uses_millimetres_for_face_contact(loaded_client):
    page = loaded_client.get('/shots?cols=impact_height,impact_offset')
    row = next(r for r in page.context['shots'] if r['shot_id'] == '88edef92-702c-4d1e-8cfe-1b94f91fd809')
    assert (row['impact_height'], row['impact_offset']) == (-8, 1)


def test_report_restores_contact_only_shot_but_not_source_deleted_shot(loaded_client):
    root = loaded_client.app.state.data_dir
    raw = root / "raw" / f"{REPORT_ID}.json"
    payload = json.loads(raw.read_text())
    strokes = payload["StrokeGroups"][0]["Strokes"]
    present, removed = strokes[0]["Id"], strokes[1]["Id"]
    strokes[0]["Measurement"].pop("Carry")
    del strokes[1:]
    del payload["StrokeGroups"][1:]
    raw.write_text(json.dumps(payload))
    store = Store(root / "shotledger.db")
    store.hide_shots(REPORT_ID, [present, removed])
    store.rebuild_from_raw(raw.parent)
    page = loaded_client.get(f"/report/{REPORT_ID}")
    assert page.context["shots_n"] == 0
    assert f'data-shot="{present}"' in page.text
    assert f'data-shot="{removed}"' not in page.text
    assert 'id="manage-status"' in page.text
    restored = loaded_client.post(f"/api/reports/{REPORT_ID}/shots/unhide", json={"shot_ids": [present]})
    assert restored.json() == {"restored": 1, "visible": 1}
    assert 'onclick="unhideAllHidden()"' not in loaded_client.get(f"/report/{REPORT_ID}").text
