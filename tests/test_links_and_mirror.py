"""The share-link archive and the offline mirror of TrackMan's report pages.

No network: link liveness is injected, and the mirror's fetch of TrackMan's app
is replaced with a small fake shell that has the same shape (relative asset
paths plus the absolute reports-API URL that has to end up local).
"""
import io
import json
import sqlite3

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from conftest import REPORT_ID, SHARE_URL, ACTIVITY_URL, ACTIVITY_ID
from shotledger.api import create_app
from shotledger.archive import (archive_links, build_records, check_link,
                                merge_links_jsonl, LinkRecord)
from shotledger.ingest import ingest
from shotledger.mirror import (REMOTE_ORIGINS, loader_js, mirror_all, mirror_app,
                               mirror_report, page_html, report_payload_path)
from shotledger.store import Store
from shotledger.urlutil import ReportRef, live_share_url

API = "http://mock.local/getreport"

FAKE_SHELL = """<!doctype html><html lang="en"><head><base/><meta charset="utf-8"/>
<link rel="icon" href="./Images/favicon.ico"/>
<link href="./static/css/main.abc123.chunk.css" rel="stylesheet">
<script src="./static/js/main.abc123.chunk.js"></script>
</head><body><div id="report-root"></div><div id="spinner-root"></div>
<script>var x="https://golf-player-activities.trackmangolf.com/api/reports";</script>
</body></html>"""


def make_post(payload):
    def post(url, json=None, timeout=None, headers=None):
        class Resp:
            status_code = 200
            def raise_for_status(self):
                pass
            def json(self):
                return payload
        return Resp()
    return post


def make_get(bodies):
    """Stand in for TrackMan's web server: `{path suffix: bytes}`."""
    def get(url, timeout=None, headers=None):
        matching = [v for key, v in bodies.items() if url.endswith(key)]
        if not matching:
            raise RuntimeError(f"404 {url}")

        class Resp:
            status_code = 200
            def raise_for_status(self):
                pass
            @staticmethod
            def content():
                return matching[0]
        return Resp()
    return get


def scrape(tmp_path, primary_report, url=SHARE_URL):
    return ingest(url, data_dir=tmp_path, api_url=API, post=make_post(primary_report),
                  mirror=False)


# ---------------------------------------------------------------------
# the link archive
# ---------------------------------------------------------------------

def test_scrape_stores_the_share_url(tmp_path, primary_report):
    scrape(tmp_path, primary_report)
    reports = Store(tmp_path / "shotledger.db").list_reports()
    assert reports.iloc[0]["url"] == SHARE_URL


def test_link_archive_writes_csv_and_jsonl(tmp_path, primary_report):
    scrape(tmp_path, primary_report)
    df = archive_links(Store(tmp_path / "shotledger.db"), tmp_path)
    assert df.iloc[0]["report_id"] == REPORT_ID
    assert df.iloc[0]["url"] == SHARE_URL
    assert df.iloc[0]["link_status"] == "alive"       # it resolved: we just scraped it
    assert bool(df.iloc[0]["shots_archived"])          # raw JSON is on disk

    csv_text = (tmp_path / "links.csv").read_text()
    assert "report_id" in csv_text and SHARE_URL in csv_text
    line = (tmp_path / "links.jsonl").read_text().strip()
    assert json.loads(line)["report_id"] == REPORT_ID   # JSON Lines: one object per line


def test_link_archive_backfills_when_no_url_is_stored(tmp_path, primary_report):
    """Reports scraped before URLs were kept still get a clickable link."""
    scrape(tmp_path, primary_report)
    store = Store(tmp_path / "shotledger.db")
    store.upsert_report(REPORT_ID, url=None, session_date="2026-12-01", shot_count=40)
    store.set_first_seen_at(REPORT_ID, "2026-12-01T00:00:00+00:00")
    records = build_records(store, tmp_path)
    assert records[0].url == ""
    # …and the raw JSON tells us we have it, which is the part that matters later
    assert records[0].shots_archived == "yes"
    assert records[0].first_seen_at == "2026-12-01T00:00:00+00:00"


def test_report_ref_rebuilds_a_share_url():
    ref = ReportRef(report_id="abc-123", ball_type="Premium", altitude=0.0,
                    temperature=25.0)
    url = ref.share_url()
    assert "r=abc-123" in url and "nd_ballType=Premium" in url
    assert "nd_altitude=0&" in url           # 42.0 → 42, like a pasted link


def test_live_url_follows_the_reports_own_id(primary_report):
    """A re-shared link can carry an older id; the payload's id opens the report."""
    assert live_share_url("https://x.test/?r=old-id", primary_report).endswith(
        f"r={REPORT_ID}")
    # a link already carrying the report's id is kept verbatim, extras and all
    assert live_share_url(SHARE_URL, primary_report) == SHARE_URL


def test_live_url_of_an_activity_keeps_the_activity_param(primary_report):
    # The payload's canonical Id is REPORT_ID, different from the activity id in
    # the link; the re-opened link must update the `a` it came in, not add an `r`.
    live = live_share_url(ACTIVITY_URL, primary_report)
    assert f"a={REPORT_ID}" in live and f"a={ACTIVITY_ID}" not in live
    assert "r=" not in live
    # an activity link already carrying the payload's own id is kept verbatim
    assert live_share_url(f"https://x.test/?a={REPORT_ID}", primary_report) == (
        f"https://x.test/?a={REPORT_ID}")


def test_rebuild_keeps_urls_and_link_history(tmp_path, primary_report):
    """The raw JSON has no URL: rebuilding must not cost you the link history."""
    scrape(tmp_path, primary_report)
    store = Store(tmp_path / "shotledger.db")
    store.set_first_seen_at(REPORT_ID, "2026-11-01T00:00:00+00:00")
    store.mark_link_seen(REPORT_ID, "alive", seen_at="2026-11-02T00:00:00+00:00")

    store.rebuild_from_raw(tmp_path / "raw")
    meta = store.report_metadata()[REPORT_ID]
    assert meta["url"] == SHARE_URL
    assert meta["first_seen_at"] == "2026-11-01T00:00:00+00:00"
    assert meta["last_seen_at"] == "2026-11-02T00:00:00+00:00"
    assert meta["shot_count"] == 40


def test_old_database_gains_the_link_columns(tmp_path):
    db = tmp_path / "shotledger.db"
    conn = sqlite3.connect(db)
    conn.execute("""CREATE TABLE reports (report_id TEXT PRIMARY KEY, url TEXT,
        fetched_at TEXT, session_date TEXT, ball_type TEXT, altitude REAL,
        temperature REAL, shot_count INTEGER)""")
    conn.execute("INSERT INTO reports (report_id, url) VALUES ('r1', 'http://x')")
    conn.commit()
    conn.close()

    store = Store(db)
    meta = store.report_metadata()
    assert meta["r1"]["url"] == "http://x"          # history preserved
    assert set(meta["r1"]) >= {"first_seen_at", "last_seen_at", "link_status"}


def test_check_link_records_alive_then_expired(tmp_path, primary_report):
    scrape(tmp_path, primary_report)
    store = Store(tmp_path / "shotledger.db")
    record = build_records(store, tmp_path)[0]
    record.link_status = record.last_seen_at = None     # as if never checked

    check_link(record, is_alive=lambda r: False)
    assert record.link_status == "expired"
    assert record.last_seen_at is None               # never confirmed, nothing to keep

    check_link(record, is_alive=lambda r: True)
    assert record.link_status == "alive" and record.last_seen_at


def test_expired_link_never_overwrites_a_confirmed_alive_one():
    """Knowing a URL once resolved is worth more than knowing it doesn't now."""
    record = LinkRecord(report_id=REPORT_ID, url=SHARE_URL, link_status="alive",
                        last_seen_at="2026-12-01T00:00:00+00:00")
    check_link(record, is_alive=lambda r: False)
    assert record.link_status == "alive"
    assert record.last_seen_at == "2026-12-01T00:00:00+00:00"


def test_merge_links_jsonl_unions_reports(tmp_path, primary_report):
    scrape(tmp_path, primary_report)
    archive_links(Store(tmp_path / "shotledger.db"), tmp_path)
    mine = tmp_path / "links.jsonl"
    theirs = tmp_path / "other.jsonl"
    theirs.write_text(json.dumps({"report_id": "other-report",
                                  "url": "https://web-dynamic-reports.trackmangolf.com/?r=other-report",
                                  "session_date": "2026-01-05", "shot_count": 12,
                                  "shots_archived": "yes"}) + "\n")
    merged = merge_links_jsonl([mine, theirs])
    assert set(merged["report_id"]) == {REPORT_ID, "other-report"}
    # one row per report, oldest first: the archive reads as a timeline
    assert list(merged.sort_values("session_date")["session_date"]) == [
        "2026-01-05", "2026-12-01"]


def test_archive_links_does_not_fetch_by_default(tmp_path, primary_report, monkeypatch):
    """Refreshing the link files happens after every scrape; it must stay offline."""
    scrape(tmp_path, primary_report)
    monkeypatch.setattr("shotledger.archive.report_link_alive",
                        lambda *a, **k: pytest.fail("must not fetch"))
    archive_links(Store(tmp_path / "shotledger.db"), tmp_path)


def test_check_links_config_for_mocks_and_env(monkeypatch):
    from shotledger.config import mirror_enabled, mirrors_real_trackman

    monkeypatch.delenv("SHOTLEDGER_MIRROR", raising=False)
    assert mirrors_real_trackman("https://golf-player-activities.trackmangolf.com"
                                 "/api/reports/getreport")
    assert not mirrors_real_trackman("http://127.0.0.1:8765/api/reports/getreport")
    assert not mirror_enabled("http://mock.local/getreport")
    assert mirror_enabled("https://golf-player-activities.trackmangolf.com"
                          "/api/reports/getreport")


def test_mirror_off_env_forces_it_off_even_for_real_trackman(monkeypatch):
    from shotledger.config import mirror_enabled
    monkeypatch.setenv("SHOTLEDGER_MIRROR", "off")
    assert not mirror_enabled("https://golf-player-activities.trackmangolf.com"
                              "/api/reports/getreport")


# ---------------------------------------------------------------------
# the mirror
# ---------------------------------------------------------------------

def _bodies():
    return {
        "/": FAKE_SHELL.encode(),
        "static/css/main.abc123.chunk.css": b"body{color:red}",
        "static/js/main.abc123.chunk.js": b'var a="https://golf-player-activities'
                                          b'.trackmangolf.com/api/reports";',
        "Images/favicon.ico": b"\x00\x01",
    }


def test_mirror_app_copies_the_app_and_localises_its_api(tmp_path):
    written = mirror_app(tmp_path / "mirror", get=make_get(_bodies()))
    app = tmp_path / "mirror" / "app"
    assert (app / "index.html").exists()
    assert "static/js/main.abc123.chunk.js" in written
    html = (app / "index.html").read_text()
    for origin in REMOTE_ORIGINS:
        assert origin not in html                       # nothing left to fetch remotely
    # The copy resolves its own assets from its own folder, never from TrackMan.
    assert '<base href="./">' in html
    bundle = (app / "static" / "js" / "main.abc123.chunk.js").read_text()
    assert "/_trackman-api" in bundle
    assert (app / "_mirror-loader.js").exists()


def test_mirror_app_refuses_a_shell_it_cannot_rewire(tmp_path):
    """A mirror that still calls TrackMan looks fine today and is empty when the
    link expires — the one failure mode it exists to prevent."""
    def get(url, timeout=None, headers=None):
        class Resp:
            @staticmethod
            def content():
                # The reports host is gone from the markup, as it would be in a
                # future version of the app: nothing left to rewire.
                return b'<html><head></head><body><div id="report-root"></div></body></html>'
        return Resp()
    with pytest.raises(RuntimeError, match="Not mirroring"):
        mirror_app(tmp_path / "mirror", get=get)
    assert not (tmp_path / "mirror" / "app" / "index.html").exists()


def test_mirror_report_embeds_the_payload(tmp_path, primary_report):
    page = mirror_report(REPORT_ID, primary_report, tmp_path, get=make_get(_bodies()))
    assert page == tmp_path / "mirror" / f"{REPORT_ID}.html"
    html = page.read_text()
    assert f'"{REPORT_ID}"' in html
    assert "StrokeGroups" in html                       # the whole report, no network
    assert "./_mirror-loader.js" in html
    assert './static/js/main.abc123.chunk.js' in html


def test_mirror_all_writes_pages_from_raw(tmp_path, primary_report, archived_store):
    """Everything in raw/ gets a page — the whole real archive, in id order."""
    archived_store()  # stage all 23 reports' raw copies (plus their shots)
    pages = mirror_all(tmp_path, get=make_get(_bodies()))
    assert len(pages) == 23
    assert [p.stem for p in pages] == sorted(p.stem for p in pages)
    assert all("StrokeGroups" in p.read_text() for p in pages)
    assert (tmp_path / "mirror" / f"{REPORT_ID}.html") in pages


def test_mirror_all_skips_pages_that_exist(tmp_path, primary_report):
    scrape(tmp_path, primary_report)
    mirror_report(REPORT_ID, primary_report, tmp_path, get=make_get(_bodies()))
    assert mirror_all(tmp_path, get=make_get(_bodies())) == []

    rewritten = mirror_all(tmp_path, only_missing=False, get=make_get(_bodies()))
    assert [p.stem for p in rewritten] == [REPORT_ID]
    assert "StrokeGroups" in rewritten[0].read_text()


def test_mirror_rebuild_prefers_current_snapshot_over_old_link_copy(tmp_path, primary_report):
    scrape(tmp_path, primary_report, url=ACTIVITY_URL)
    raw = tmp_path / 'raw'
    (raw / f'{ACTIVITY_ID}.json').write_text(json.dumps(dict(primary_report, oldSnapshot=True)))
    [page] = mirror_all(tmp_path, get=make_get(_bodies()))
    assert page.stem == REPORT_ID
    assert 'oldSnapshot' not in page.read_text()


def test_all_upstream_hidden_report_still_has_session_page(tmp_path, primary_report):
    ids = [s['Id'] for g in primary_report['StrokeGroups'] for s in g['Strokes']]
    scrape(tmp_path, dict(primary_report, Settings={'HiddenShots': ids}), url=ACTIVITY_URL)
    client = TestClient(create_app(data_dir=tmp_path))
    response = client.get(f'/report/{REPORT_ID}')
    assert ACTIVITY_URL.split('?')[0] in response.text
    assert '2026-12-01' in response.text  # the primary report's real session date


def test_mirror_page_has_only_its_own_base(tmp_path, primary_report):
    """One `<base>`, and it is ours.

    The browser obeys the *first* base and ignores the rest, so a copied
    `<base href="https://web-dynamic-reports.trackmangolf.com/">` left in the page
    would send every asset back to TrackMan: a mirror that looks perfect today and
    renders blank the day the link expires.
    """
    page = mirror_report(REPORT_ID, primary_report, tmp_path, get=make_get(_bodies()))
    html = page.read_text()
    assert "web-dynamic-reports.trackmangolf.com" not in html
    # the only `<base` in the page is the one inside our document.write string, and
    # it is what resolves every app-relative tag: server path, or app/ on disk.
    assert html.count("<base") == 1
    assert '"http:"' in html and '"/_mirror_app/"' in html


def test_mirror_page_injects_in_the_order_the_app_needs(tmp_path, primary_report):
    """Payload, then `?r=`, then the shim, then TrackMan's bundles.

    Each one only works if it runs before the thing after it: the shim answers the
    report fetch the bundle makes, and the bundle reads the report id from the URL
    once, at startup. Appending them at the end of the body — after TrackMan's own
    `<script>` tags — would look identical and do nothing.
    """
    page = mirror_report(REPORT_ID, primary_report, tmp_path, get=make_get(_bodies()))
    html = page.read_text()
    bundle = 'src="./static/js/main.abc123.chunk.js"'
    order = [html.find("window.__SHOTLEDGER_MIRROR__ = "),
             html.find("searchParams.set('r'"),
             html.find('src="./_mirror-loader.js"'),
             # the app's own tag, at the end of the body — ours must precede it
             html.rfind(bundle)]
    assert all(i >= 0 for i in order), order
    assert order == sorted(order), order


def test_page_html_loads_app_locally():
    html = page_html("rep-1", '{"a":1}', FAKE_SHELL)
    assert 'src="./static/js/main.abc123.chunk.js"' in html
    assert 'src="./_mirror-loader.js"' in html          # the shim, before the bundle
    assert "searchParams.set('r'" in html               # the app's own ?r= trick
    assert "window.__SHOTLEDGER_MIRROR__" in html
    # every asset hangs off the base: /_mirror_app/ when served, app/ on disk
    assert '"/_mirror_app/" : "app/"' in html


def test_loader_js_answers_getreport_from_the_embedded_payload():
    js = loader_js()
    assert "/_mirror-report/" in js
    assert json.dumps(sorted(REMOTE_ORIGINS.values())) in js


def test_report_payload_path_finds_the_reports_own_id(tmp_path, primary_report):
    scrape(tmp_path, primary_report)
    assert report_payload_path(tmp_path, REPORT_ID).name == f"{REPORT_ID}.json"
    assert report_payload_path(tmp_path, "nope") is None


# ---------------------------------------------------------------------
# served by the dashboard
# ---------------------------------------------------------------------

@pytest.fixture
def client(tmp_path, primary_report):
    """A dashboard whose scraping is mocked, with one report already stored.

    `SHOTLEDGER_MIRROR=off`: the report API is a mock, so a mirror would copy
    someone else's app shell — and the tests must not reach the network.
    """
    def ingest_fn(url, **kwargs):
        return ingest(url, data_dir=tmp_path, api_url=API,
                      post=make_post(primary_report), mirror=False)
    app = create_app(data_dir=tmp_path, ingest_fn=ingest_fn)
    test_client = TestClient(app)
    test_client.post("/api/reports", json={"url": SHARE_URL},
                     headers={"origin": "http://testserver"})
    return test_client, tmp_path


def test_dashboard_pages_for_links(client):
    client_, tmp_path = client
    client_.post("/api/reports", json={"url": SHARE_URL},
                 headers={"origin": "http://testserver"})
    resp = client_.get("/links")
    assert resp.status_code == 200
    assert REPORT_ID in resp.text and SHARE_URL in resp.text
    assert "JSON only" in resp.text or "mirrored" in resp.text

    csv_rows = pd.read_csv(io.StringIO(client_.get("/links.csv").text))
    assert csv_rows.iloc[0]["report_id"] == REPORT_ID

    lines = client_.get("/links.jsonl").text.strip().splitlines()
    assert json.loads(lines[0])["report_id"] == REPORT_ID


def test_scrape_endpoint_writes_the_link_archive(client):
    _, tmp_path = client
    assert (tmp_path / "links.csv").exists() and (tmp_path / "links.jsonl").exists()


def test_mirror_routes_serve_archived_json(client, monkeypatch):
    client_, _ = client
    resp = client_.post("/_trackman-api/api/reports/getreport",
                        json={"ReportId": REPORT_ID})
    assert resp.status_code == 200
    assert resp.json()["Id"] == REPORT_ID

    missing = client_.post("/_trackman-api/api/reports/getreport",
                           json={"ReportId": "unknown"})
    assert missing.status_code == 404
    assert client_.get("/_mirror-report/" + REPORT_ID).status_code == 200
    # An id you never archived is asked of TrackMan — and only when the reports API
    # really is TrackMan's. Here it's a mock, so nobody is called and the answer is
    # a 404 that says what to do.
    monkeypatch.setattr("shotledger.scraper.fetch_report",
                        lambda *a, **k: pytest.fail("must not fetch"))
    assert client_.get("/_mirror-report/unknown-id").status_code == 404


def test_mirror_routes_do_not_swallow_dashboard_urls(client):
    """A two-segment dashboard URL must still be a dashboard URL."""
    client_, _ = client
    assert client_.get("/shots").status_code == 200
    assert client_.get("/club/Pitching%20Wedge").status_code == 200
    assert client_.get("/healthz").status_code == 200
    assert client_.get("/no-such-page/x").status_code == 404


def test_check_links_endpoint_actually_checks(client, monkeypatch):
    """The button's whole job is re-opening the links; a rewrite is not a check."""
    client_, _ = client
    seen = []
    monkeypatch.setattr("shotledger.archive.report_link_alive",
                        lambda ref, timeout=None: seen.append(ref) or True)
    resp = client_.post("/api/links/check", headers={"origin": "http://testserver"})
    assert resp.status_code == 200
    assert resp.json() == {"checked": 1, "alive": 1, "expired": 0}
    assert len(seen) == 1

    # …the status is stored, and `?unknown=1` leaves a checked link alone
    meta = Store(client_.app.state.data_dir / "shotledger.db").report_metadata()
    assert meta[REPORT_ID]["link_status"] == "alive"
    seen.clear()
    client_.post("/api/links/check?unknown=1", headers={"origin": "http://testserver"})
    assert seen == []


def test_report_page_offers_the_link_and_says_whats_archived(client):
    client_, _ = client
    body = client_.get(f"/report/{REPORT_ID}").text
    assert SHARE_URL in body                            # the live link
    assert "not mirrored yet" in body                   # mock API: nothing mirrored


def test_mirrors_page_lists_saved_pages(client):
    client_, tmp_path = client
    assert client_.get("/mirrors").status_code == 200
    mirror_report(REPORT_ID, json.loads((tmp_path / "raw" / f"{REPORT_ID}.json")
                                        .read_text()), tmp_path, get=make_get(_bodies()))
    body = client_.get("/mirrors").text
    assert REPORT_ID in body and f'href="/{REPORT_ID}"' in body


def test_mirrored_report_page_is_served_at_its_id(client):
    client_, tmp_path = client
    payload = json.loads((tmp_path / "raw" / f"{REPORT_ID}.json").read_text())
    mirror_report(REPORT_ID, payload, tmp_path, get=make_get(_bodies()))
    resp = client_.get(f"/{REPORT_ID}")
    assert resp.status_code == 200
    assert "StrokeGroups" in resp.text
    # …and the copied app's assets are served
    assert client_.get("/_mirror_app/static/css/main.abc123.chunk.css").status_code == 200
    redirect = client_.get(f"/mirror/{REPORT_ID}", follow_redirects=False)
    assert redirect.status_code == 307 and redirect.headers["location"] == f"/{REPORT_ID}"

