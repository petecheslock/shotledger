import json

import pytest
from datetime import date, timedelta
from fastapi.testclient import TestClient

from shotledger.api import create_app
from shotledger.store import Store
from conftest import REPORT_ID, SHARE_URL

PRIMARY_CLUBS = {"Pitching Wedge", "50 Wedge", "7 Iron", "8 Iron"}


def make_post(payload, status=200):
    def post(url, json=None, timeout=None, headers=None):
        class Resp:
            status_code = status
            def raise_for_status(self):
                if status >= 400:
                    raise RuntimeError(f"HTTP {status}")
            def json(self):
                return payload
        return Resp()
    return post


@pytest.fixture
def client(tmp_path, primary_report):
    def ingest_fn(url, **kwargs):
        from shotledger.ingest import ingest
        return ingest(url, data_dir=tmp_path, api_url="http://mock.local/getreport",
                      post=make_post(primary_report))

    app = create_app(data_dir=tmp_path, ingest_fn=ingest_fn)
    return TestClient(app)


@pytest.fixture
def full_client(tmp_path, archived_store):
    # Dashboard over the whole raw archive: 23 reports, 429 shots. Scraping
    # answers from the primary report, so scrape/hide/rebuild act on a real
    # report stored among all the real ones.
    archived_store()

    def ingest_fn(url, **kwargs):
        from shotledger.ingest import ingest
        payload = json.loads((tmp_path / "raw" / f"{REPORT_ID}.json").read_text())
        return ingest(url, data_dir=tmp_path, api_url="http://mock.local/getreport",
                      post=make_post(payload))

    app = create_app(data_dir=tmp_path, ingest_fn=ingest_fn)
    return TestClient(app)


def post_scrape(client, url=SHARE_URL):
    return client.post("/api/reports", json={"url": url},
                       headers={"origin": "http://testserver"})


def test_scrape_endpoint_happy_path(client):
    resp = post_scrape(client)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["report_id"] == REPORT_ID
    assert body["shot_count"] == 40
    assert set(body["clubs"]) == PRIMARY_CLUBS


def test_scrape_endpoint_bad_url_400(client):
    resp = post_scrape(client, "https://example.com/nope")
    assert resp.status_code == 400
    assert "report id" in resp.json()["detail"].lower()


def test_scrape_endpoint_expired_report_400(tmp_path):
    def failing_ingest(url, **kwargs):
        from shotledger.ingest import IngestError
        raise IngestError("The report link may have expired.")
    app = create_app(data_dir=tmp_path, ingest_fn=failing_ingest)
    resp = TestClient(app).post("/api/reports", json={"url": SHARE_URL},
                                headers={"origin": "http://testserver"})
    assert resp.status_code == 400
    assert "expired" in resp.json()["detail"].lower()


def test_scrape_requires_matching_origin(client):
    resp = client.post("/api/reports", json={"url": SHARE_URL},
                       headers={"origin": "https://evil.example.com"})
    assert resp.status_code == 403


def test_scrape_empty_body_422(client):
    resp = client.post("/api/reports", json={"url": "   "},
                       headers={"origin": "http://testserver"})
    assert resp.status_code in (400, 422)


@pytest.mark.parametrize("which", ["client", "full_client"])
def test_stats_and_shots_endpoints(which, request):
    client = request.getfixturevalue(which)
    post_scrape(client)
    stats = client.get("/api/stats").json()
    assert {"club", "shots", "carry_shots", "longest", "avg", "middle", "middle_60",
            "shortest", "carry_p20", "carry_p80", "avg_side", "side_stdev"} <= set(stats[0])
    assert PRIMARY_CLUBS <= {row["club"] for row in stats}

    shots = client.get("/api/shots").json()
    assert len(shots) >= 40
    seven = client.get("/api/shots?club=7 Iron").json()
    assert len(seven) >= 10
    latest = client.get("/api/shots?scope=latest").json()
    assert latest  # newest session(s) only; non-empty either way

    history = client.get("/api/history").json()
    assert history

    reports = client.get("/api/reports").json()
    assert any(r["report_id"] == REPORT_ID for r in reports)

    assert client.get("/healthz").json()["status"] == "ok"


@pytest.mark.parametrize("which", ["client", "full_client"])
def test_dispersion_endpoints(which, request):
    client = request.getfixturevalue(which)
    post_scrape(client)
    resp = client.get("/api/dispersion")
    assert resp.status_code == 200
    rows = resp.json()
    assert PRIMARY_CLUBS <= {row["club"] for row in rows}
    assert {"club", "middle_side_robust", "lr_sigma", "lr_sigma_robust",
            "fb_sigma", "fb_sigma_robust", "lr_sigma_pct",
            "window_lo", "window_hi"} <= set(rows[0])
    hist = client.get("/api/dispersion/history").json()
    assert hist
    assert "session_date" in hist[0]


def test_aim_zone_endpoint(client):
    post_scrape(client)
    rows = client.get("/api/dispersion/aim").json()
    assert len(rows) == 4  # the 4 clubs of the one stored report
    assert {"club", "aim_side_yd", "radius_68", "radius_95",
            "semi_x_95", "semi_y_95", "worst_case_from_aim_yd"} <= set(rows[0])


def test_aim_window_endpoint(client):
    post_scrape(client)
    rows = client.get("/api/dispersion/window").json()
    assert len(rows) == 4
    assert {"club", "side_left_yd", "side_right_yd", "carry_short_yd",
            "carry_long_yd", "width_yd", "depth_yd", "aim_side_yd",
            "aim_carry_yd", "robust_width_yd", "robust_depth_yd"} <= set(rows[0])


def test_aim_window_endpoint_follows_scope(client):
    """Scoped views must shrink the window; all-time extremes are only for 'all'."""
    post_scrape(client)
    everything = client.get("/api/dispersion/window").json()
    one_club = client.get("/api/dispersion/window?club=7%20Iron").json()
    assert len(one_club) == 1
    assert one_club[0]["club"] == "7 Iron"
    assert len(everything) == 4


def test_dispersion_bad_scope_400(client):
    assert client.get("/api/dispersion?scope=nope").status_code == 400


def test_dispersion_mode_scopes_and_validates(client):
    """mode=all is the historical payload; mode=centre re-computes every
    statistic on centre strikes only, shrinking per-club counts bag-wide."""
    post_scrape(client)
    everything = client.get("/api/dispersion").json()
    same_default = client.get("/api/dispersion?mode=all").json()
    assert everything == same_default  # backward compatible, untouched
    centre = client.get("/api/dispersion?mode=centre").json()
    by_club = {row["club"]: row for row in everything}
    for row in centre:
        assert 0 < row["shots"] <= by_club[row["club"]]["shots"]
    assert any(row["shots"] < by_club[row["club"]]["shots"] for row in centre)
    # the scoped rows feed the same statistics, so sigmas follow the subset
    seven = next(r for r in centre if r["club"] == "7 Iron")
    assert seven["side_shots"] <= by_club["7 Iron"]["side_shots"]
    assert client.get("/api/dispersion?mode=recent").status_code == 400


def test_api_dispersion_centre_mode_matches_the_gapping_oracle(full_client):
    """One shared 16 mm definition across pages: the clubs the gapping API
    counts centre strikes for are exactly the clubs the scoped dispersion API
    reports, with the same shot counts."""
    gapping = full_client.get("/api/gapping").json()
    expected = {lane["club"]: len(lane["shot_ids"])
                for lane in gapping["lanes"] if lane["shot_ids"]}
    rows = {row["club"]: row for row in full_client.get("/api/dispersion?mode=centre").json()}
    # Gapping requires a finite carry as well, so its clubs are a subset —
    # every count it reports must agree shot-for-shot with the scoped filter.
    assert set(rows) >= set(expected)
    for club, shots in expected.items():
        assert rows[club]["shots"] == shots, club


def test_stats_bad_scope_400(client):
    resp = client.get("/api/stats?scope=bogus")
    assert resp.status_code == 400


def test_scrape_archives_to_env_configured_dir(tmp_path, monkeypatch, primary_report):
    """SHOTLEDGER_ARCHIVE_DIR is what docker compose sets; scrapes must honour it."""
    archive = tmp_path / "vault"
    monkeypatch.setenv("SHOTLEDGER_ARCHIVE_DIR", str(archive))
    data_dir = tmp_path / "data"

    def ingest_fn(url, **kwargs):
        from shotledger.ingest import ingest
        return ingest(url, data_dir=data_dir, api_url="http://mock.local/getreport",
                      post=make_post(primary_report), **kwargs)

    app = create_app(data_dir=data_dir, ingest_fn=ingest_fn)
    resp = TestClient(app).post("/api/reports", json={"url": SHARE_URL},
                               headers={"origin": "http://testserver"})
    assert resp.status_code == 201, resp.text
    assert (archive / f"{REPORT_ID}.json").exists()


def test_explicit_archive_dir_argument_overrides_env(tmp_path, monkeypatch):
    monkeypatch.setenv("SHOTLEDGER_ARCHIVE_DIR", str(tmp_path / "from-env"))
    from shotledger.config import archive_dir_from_env, resolve_archive_dir
    explicit = tmp_path / "from-arg"
    assert resolve_archive_dir(explicit) == explicit
    assert archive_dir_from_env() == tmp_path / "from-env"


# ---------------------------------------------------------------------------
# hide / unhide endpoints
# ---------------------------------------------------------------------------

H = {"origin": "http://testserver"}


def scraped(client):
    assert post_scrape(client).status_code == 201
    body = client.get("/api/shots").json()
    return body


def some_ids(shots, n=2):
    return sorted(s["shot_id"] for s in shots)[:n]


@pytest.mark.parametrize("which", ["client", "full_client"])
def test_hide_and_unhide_roundtrip(which, request):
    client = request.getfixturevalue(which)
    scraped(client)
    shots = [s for s in client.get("/api/shots").json() if s["report_id"] == REPORT_ID]
    total = len(client.get("/api/shots").json())
    ids = some_ids(shots, 2)

    resp = client.post(f"/api/reports/{REPORT_ID}/shots/hide", json={"shot_ids": ids},
                       headers=H)
    assert resp.status_code == 200 and resp.json() == {"hidden": 2,
                                                       "remaining": len(shots) - 2}
    assert len(client.get("/api/shots").json()) == total - 2

    hidden = client.get(f"/api/reports/{REPORT_ID}/shots/hidden").json()
    assert {h["shot_id"] for h in hidden} == set(ids)
    for h in hidden:  # full metric data, from raw, plus the timestamp
        assert h["carry_yd"] is not None and h["club"]
        assert h["hidden_at"]

    resp = client.post(f"/api/reports/{REPORT_ID}/shots/unhide", json={"shot_ids": ids},
                       headers=H)
    assert resp.json() == {"restored": 2, "visible": len(shots)}
    assert len(client.get("/api/shots").json()) == total
    assert client.get(f"/api/reports/{REPORT_ID}/shots/hidden").json() == []


def test_hidden_shots_have_full_rows_and_report_page_shows_them(client):
    shots = scraped(client)
    ids = some_ids(shots, 1)
    client.post(f"/api/reports/{REPORT_ID}/shots/hide", json={"shot_ids": ids}, headers=H)
    page = client.get(f"/report/{REPORT_ID}")
    assert page.status_code == 200
    assert "Hidden (1)" in page.text and "Unhide" in page.text
    assert "Remove all" in page.text


def test_report_page_survives_hiding_every_shot(client):
    shots = scraped(client)
    all_ids = [s["shot_id"] for s in shots]
    resp = client.post(f"/api/reports/{REPORT_ID}/shots/hide",
                       json={"shot_ids": all_ids}, headers=H)
    assert resp.json()["remaining"] == 0
    page = client.get(f"/report/{REPORT_ID}")  # no stats/map left, manage list still there
    assert page.status_code == 200
    assert f"Hidden ({len(all_ids)})" in page.text


def test_hide_requires_selection(client):
    scraped(client)
    resp = client.post(f"/api/reports/{REPORT_ID}/shots/hide", json={"shot_ids": []},
                       headers=H)
    assert resp.status_code == 422  # pydantic: min_length=1
    resp = client.post("/api/reports/no-such-report/shots/hide",
                       json={"shot_ids": ["a"]}, headers=H)
    assert resp.status_code == 404


def test_hide_unknown_report_404(client):
    assert client.post("/api/reports/nope-nope/shots/hide", json={"shot_ids": ["a"]},
                       headers=H).status_code == 404


def test_shot_detail_endpoint(client):
    shots = scraped(client)
    sid = some_ids(shots, 1)[0]
    resp = client.get(f"/api/shots/{REPORT_ID}/{sid}")
    assert resp.status_code == 200
    row = resp.json()
    assert row["shot_id"] == sid and row["club"]
    labels = dict(row["labels"])
    assert "Carry (yd)" in labels.values() and "Spin (rpm)" in labels.values()
    # impact location is shown as TrackMan does it: mm from face centre
    assert labels["impact_height"] == "Imp. Height (mm)"
    assert labels["impact_offset"] == "Imp. Offset (mm)"
    assert "shot_id" not in labels  # header fields live outside the details list

    # a hidden shot is gone from the detail endpoint too
    client.post(f"/api/reports/{REPORT_ID}/shots/hide", json={"shot_ids": [sid]},
                headers=H)
    assert client.get(f"/api/shots/{REPORT_ID}/{sid}").status_code == 404


@pytest.mark.parametrize("which", ["client", "full_client"])
def test_rebuild_endpoint_keeps_hidden_shots_hidden(which, request, tmp_path):
    client = request.getfixturevalue(which)
    scraped(client)
    shots = [s for s in client.get("/api/shots").json() if s["report_id"] == REPORT_ID]
    total = len(client.get("/api/shots").json())
    ids = some_ids(shots, 3)
    client.post(f"/api/reports/{REPORT_ID}/shots/hide", json={"shot_ids": ids}, headers=H)
    resp = client.post("/api/reports/rebuild", headers=H)
    assert resp.status_code == 200
    # rebuild republishes every archived report; the hides are honoured in both
    assert resp.json()["rebuilt"] == total - 3
    assert len(client.get("/api/shots").json()) == total - 3
    assert len([s for s in client.get("/api/shots").json()
                if s["report_id"] == REPORT_ID]) == len(shots) - 3


def test_rebuild_endpoint_without_raw_dir(tmp_path):
    app = create_app(data_dir=tmp_path, ingest_fn=lambda url, **kw: None)
    resp = TestClient(app).post("/api/reports/rebuild", headers=H)
    assert resp.status_code == 404


def test_mirror_rebuild_endpoint(client, monkeypatch):
    from shotledger import api as api_module
    calls = []

    def fake_mirror_all(data_dir, only_missing=True, get=None):
        calls.append(only_missing)
        return []

    monkeypatch.setattr(api_module, "mirror_all", fake_mirror_all)
    resp = client.post("/api/mirror/rebuild", headers=H)
    assert resp.status_code == 200 and resp.json()["mirrored"] == 0
    assert calls == [False], "the rebuild endpoint must overwrite existing pages"


def test_cross_origin_hide_rejected(client):
    shots = scraped(client)
    resp = client.post(f"/api/reports/{REPORT_ID}/shots/hide",
                       json={"shot_ids": some_ids(shots, 1)},
                       headers={"origin": "http://evil.example"})
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# date-range query params (from / to)
# ---------------------------------------------------------------------------

def test_api_from_to_filter(client):
    scraped(client)
    all_shots = client.get("/api/shots").json()
    d0 = min(s["session_date"] for s in all_shots)
    d1 = max(s["session_date"] for s in all_shots)

    got = client.get(f"/api/shots?from={d1}").json()
    assert got and all(s["session_date"] >= d1 for s in got)
    got = client.get(f"/api/shots?to={d0}").json()
    assert got and all(s["session_date"] <= d0 for s in got)
    both = client.get(f"/api/shots?from={d0}&to={d1}").json()
    assert len(both) == len(all_shots)          # inclusive on both ends
    yesterday = (date.fromisoformat(d0) - timedelta(days=1)).isoformat()
    assert client.get(f"/api/shots?to={yesterday}").json() == []


def test_api_from_to_on_derived_endpoints(client):
    scraped(client)
    d1 = max(s["session_date"] for s in client.get("/api/shots").json())
    for endpoint in ("/api/stats", "/api/dispersion", "/api/dispersion/history",
                     "/api/dispersion/aim", "/api/dispersion/window", "/api/history"):
        wide = client.get(endpoint).json()
        tight_response = client.get(f"{endpoint}?from={d1}&to={d1}")
        assert tight_response.status_code == 200, endpoint
        tight = tight_response.json()
        assert len(tight) <= len(wide) and tight, endpoint


def test_api_bad_range_dates_400(client):
    scraped(client)
    resp = client.get("/api/shots?from=yesterday")
    assert resp.status_code == 400 and "Invalid" in resp.json()["detail"]
    assert client.get("/api/shots?to=13/13/2026").status_code == 400


def test_api_reversed_range_and_conflicting_lower_bounds_400(client):
    scraped(client)
    reversed_range = client.get("/api/shots?from=2026-12-31&to=2026-01-01")
    assert reversed_range.status_code == 400
    assert "reversed" in reversed_range.json()["detail"]

    conflict = client.get("/api/shots?since=2026-02-01&from=2026-01-01")
    assert conflict.status_code == 400
    assert "must match" in conflict.json()["detail"]


def test_api_legacy_since_and_explicit_range_interoperate(client):
    scraped(client)
    shots = client.get("/api/shots").json()
    session_date = max(s["session_date"] for s in shots)
    legacy = client.get(f"/api/shots?scope=all&since={session_date}")
    explicit = client.get(f"/api/shots?scope=all&from={session_date}")
    assert legacy.status_code == explicit.status_code == 200
    assert legacy.json() == explicit.json()

    matching = client.get(
        f"/api/shots?since={session_date}&from={session_date}&to={session_date}")
    assert matching.status_code == 200 and matching.json() == explicit.json()

    assert client.get(f"/api/shots?scope=latest&from={session_date}").status_code == 400
    assert client.get(f"/api/shots?scope=latest&since={session_date}").status_code == 400


def test_api_rejects_hidden_all_time_alias(client):
    assert client.get("/api/shots?scope=all-time").status_code == 400
    assert client.get("/api/stats?scope=all-time").status_code == 400


def test_filter_parameters_are_documented_in_openapi(client):
    docs_response = client.get("/api/openapi.json")
    assert docs_response.status_code == 200
    schema = docs_response.json()
    for path in ("/api/shots", "/api/stats", "/api/dispersion", "/api/history"):
        parameters = schema["paths"][path]["get"]["parameters"]
        by_name = {parameter["name"]: parameter for parameter in parameters}
        assert {"scope", "since", "from", "to", "club"} <= set(by_name)
        assert by_name["from"]["description"]
        assert by_name["to"]["description"]


# ---------------------------------------------------------------------------
# version footer / /api/version
# ---------------------------------------------------------------------------

def test_api_version_endpoint(client):
    body = client.get("/api/version").json()
    assert body["version"] == "0.1.0"
    assert body["sha"]  # env > _buildinfo > git > "unknown"; never empty


# ---------------------------------------------------------------------------
# system endpoints
# ---------------------------------------------------------------------------

def test_system_restart_exits_via_injected_fn(client):
    calls = []
    client.app.state.shutdown_fn = lambda: calls.append(1)
    resp = client.post("/api/system/restart", headers={"origin": "http://testserver"})
    assert resp.status_code == 200 and resp.json()["restarting"] is True
    import time
    time.sleep(0.8)  # the timer fires after the response, like the real thing
    assert calls == [1]


def test_system_restart_requires_same_origin(client):
    resp = client.post("/api/system/restart", headers={"origin": "http://evil.example"})
    assert resp.status_code == 403


def test_system_backup_creates_file(client):
    post_scrape(client)
    resp = client.post(
        "/api/system/backup", headers={"origin": "http://testserver"})
    assert resp.status_code == 200
    body = resp.json()
    target = client.app.state.data_dir / body["name"]
    assert target.exists() and body["shots"] > 0
    # the copy is a real, openable database
    import sqlite3
    conn = sqlite3.connect(target)
    assert conn.execute("SELECT COUNT(*) FROM shots").fetchone()[0] == body["shots"]
    conn.close()


def test_system_backup_prunes_old(client):
    post_scrape(client)
    data_dir = client.app.state.data_dir
    for i in range(7):  # more than BACKUP_KEEP, newest first by name
        (data_dir / f"shotledger-backup-2025010{i}-00000{i}.db").write_bytes(b"x")
    resp = client.post("/api/system/backup",
                       headers={"origin": "http://testserver"})
    assert resp.status_code == 200
    assert len(resp.json()["pruned"]) >= 3
    remaining = list(data_dir.glob("shotledger-backup-*.db"))
    assert len(remaining) == 5
