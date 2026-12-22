import json

import pytest
from fastapi.testclient import TestClient

from shotledger.api import create_app
from shotledger.store import Store
from shotledger.ingest import ingest
from conftest import REPORT_ID

SHARE_URL = f"https://web-dynamic-reports.trackmangolf.com/?r={REPORT_ID}"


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
def loaded_client(tmp_path, sample_report):
    def ingest_fn(url, **kwargs):
        return ingest(url, data_dir=tmp_path, api_url="http://mock.local/getreport",
                      post=make_ok_post(sample_report))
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
    resp = loaded_client.get("/club/9 Iron")
    assert resp.status_code == 404


def test_middle_60_is_distinct_from_dispersion_everywhere(loaded_client):
    explanation = "removing the shortest and longest 20%"
    for path in ("/", "/club/7 Iron", f"/report/{REPORT_ID}"):
        text = loaded_client.get(path).text
        assert "Typical carry (Middle 60)" in text
        assert explanation in text

    glossary = loaded_client.get("/dispersion").text
    assert "Typical carry (Middle 60)" in glossary
    assert "not a 68% dispersion band" in glossary
    assert "20% from each tail" in glossary
    assert "minimum sample kept" in glossary


def test_trends_page(loaded_client):
    resp = loaded_client.get("/trends")
    assert resp.status_code == 200
    assert "carry" in resp.text.lower()


def test_shots_page_and_filters(loaded_client):
    resp = loaded_client.get("/shots")
    assert resp.status_code == 200
    assert "118.48" in resp.text  # a carry value, rounded for display
    filtered = loaded_client.get("/shots?club=7 Iron")
    assert filtered.status_code == 200
    assert filtered.text.count("7 Iron") >= 10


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

    # default: the 95% set ships hidden, one trace per club (fixture has 4)
    assert sorted(hidden_traces(loaded_client.get("/").text)) == [
        "50 Wedge 2σ", "7 Iron 2σ", "8 Iron 2σ", "Pitching Wedge 2σ"]
    resp = loaded_client.post("/prefs", json={"dispersion_zones": "both"},
                              headers={"origin": "http://testserver"})
    assert resp.status_code == 200 and resp.json()["dispersion_zones"] == "both"
    assert hidden_traces(loaded_client.get("/").text) == []
    bad = loaded_client.post("/prefs", json={"dispersion_zones": "fifty"},
                             headers={"origin": "http://testserver"})
    assert bad.status_code == 422


def test_shots_csv_export(loaded_client):
    resp = loaded_client.get("/shots.csv")
    assert resp.status_code == 200
    assert "text/csv" in resp.headers["content-type"]
    assert resp.text.count("\n") == 41  # header + 40 rows


def test_scrape_page(loaded_client):
    resp = loaded_client.get("/scrape")
    assert resp.status_code == 200
    assert "<textarea" in resp.text


def test_report_page_for_session(loaded_client):
    resp = loaded_client.get(f"/report/{REPORT_ID}")
    assert resp.status_code == 200
    assert "40" in resp.text


def test_dispersion_page(loaded_client):
    resp = loaded_client.get("/dispersion")
    assert resp.status_code == 200
    for club in ("7 Iron", "Pitching Wedge"):
        assert club in resp.text
    # glossary explains the jargon
    assert "standard deviation" in resp.text.lower()
    assert "typical miss" in resp.text.lower()
    # chart figure embedded
    assert "renderFig" in resp.text
    # raw vs robust shown side by side
    assert "Robust" in resp.text
    # improvement summary present
    assert "Observed spread by practice period" in resp.text
    assert "Early shots / dates" in resp.text


def test_dispersion_page_shows_aim_zone(loaded_client):
    resp = loaded_client.get("/dispersion")
    assert resp.status_code == 200
    assert "Aim zone" in resp.text
    # headline radius columns exist
    assert "Wider axis (2σ)" in resp.text
    assert "Wider axis (1σ)" in resp.text
    # ellipses are drawn on the landing charts
    assert "ellipse" in resp.text or "circle" in resp.text.lower()


def test_dispersion_page_shows_aim_window(loaded_client):
    resp = loaded_client.get("/dispersion")
    assert resp.status_code == 200
    assert "Aim window" in resp.text
    # the box is described by its four edges in yards, plus the aim point
    for label in ("Left edge", "Right edge", "Short edge", "Long edge", "Aim at"):
        assert label in resp.text, f"missing window column: {label}"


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


def test_dispersion_page_window_matches_the_api(loaded_client):
    """The page must show the same numbers the API reports, not a second calc."""
    page = loaded_client.get("/dispersion").text
    row = loaded_client.get("/api/dispersion/window").json()[0]
    assert f'{row["width_yd"]}' in page and f'{row["depth_yd"]}' in page
    assert "aim window" in page.lower()


# ---------------------------------------------------------------------------
# report page: manage shots panel
# ---------------------------------------------------------------------------

def test_report_manage_panel_lists_shots(loaded_client):
    resp = loaded_client.get(f"/report/{REPORT_ID}")
    assert resp.status_code == 200
    assert "Manage shots" in resp.text
    assert 'id="shot-table"' in resp.text
    assert resp.text.count('class="shot-pick"') == 40
    assert "Hide selected" in resp.text


def test_report_manage_panel_hidden_section(loaded_client):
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
    resp = loaded_client.get("/?from=2026-05-01&to=2026-10-01")  # nothing in range
    assert resp.status_code == 200 and "No shots match this scope" in resp.text
    resp = loaded_client.get("/?from=2026-11-01&to=2026-12-31")  # fixture session in range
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


def test_shots_rows_open_shot_sidebar(loaded_client):
    resp = loaded_client.get("/shots")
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
    assert "40 shots" in body               # counts from the loaded fixture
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
