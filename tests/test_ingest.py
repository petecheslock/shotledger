import copy
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from shotledger.ingest import ingest, IngestError
from conftest import ACTIVITY_ID, ACTIVITY_URL, REPORT_ID, SHARE_URL
from shotledger.archive import build_records
from shotledger.store import Store


def make_post(payload, status=200, calls=None):
    def post(url, json=None, timeout=None, headers=None):
        if calls is not None:
            calls.append((url, json))

        class Resp:
            status_code = status
            def raise_for_status(self):
                if status >= 400:
                    raise RuntimeError(f"HTTP {status}")
            def json(self):
                return payload
        return Resp()
    return post


API = "http://mock.local/getreport"
# The primary session in the archive: 40 importable shots on one date, all
# four clubs below. Ids and counts are the real report's, gated by the
# checksum manifest (see tests/raw_archive.py).
PRIMARY_CLUBS = {"Pitching Wedge", "50 Wedge", "7 Iron", "8 Iron"}


def test_activity_snapshot_uses_one_id_and_keeps_original_link(tmp_path, primary_report):
    result = ingest(ACTIVITY_URL, tmp_path, API, make_post(primary_report))
    store = Store(tmp_path / "shotledger.db")
    assert result.report_id == REPORT_ID
    assert result.url == ACTIVITY_URL
    assert list(store.report_metadata()) == [REPORT_ID]
    assert set(store.load_shots()["report_id"]) == {REPORT_ID}
    assert (tmp_path / "raw" / f"{REPORT_ID}.json").is_file()
    sid = store.load_shots().iloc[0]["shot_id"]
    store.hide_shots(REPORT_ID, [sid])
    n = result.shot_count
    assert store.rebuild_from_raw(tmp_path / "raw") == n - 1
    assert store.unhide_shots(REPORT_ID, [sid], tmp_path) == 1
    assert [(r.report_id, r.url) for r in build_records(store, tmp_path)] == [
        (REPORT_ID, ACTIVITY_URL)]


def test_rebuild_repairs_legacy_split_and_combines_tombstones(tmp_path, primary_report):
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / f"{ACTIVITY_ID}.json").write_text(json.dumps(primary_report))
    store = Store(tmp_path / "shotledger.db")
    store.upsert_report(ACTIVITY_ID, url=ACTIVITY_URL.replace(ACTIVITY_ID, REPORT_ID),
                        ball_type="Custom")
    store.set_first_seen_at(ACTIVITY_ID, "2020-01-01")
    store.upsert_report(REPORT_ID, shot_count=40)  # legacy row; the rebuild fixes the count
    first, second = primary_report["StrokeGroups"][0]["Strokes"][:2]
    store.hide_shots(ACTIVITY_ID, [first["Id"]])
    store.hide_shots(REPORT_ID, [second["Id"]])
    for _ in range(2):
        assert store.rebuild_from_raw(raw) == 38
        assert set(store.report_metadata()) == {REPORT_ID}
        meta = store.report_metadata()[REPORT_ID]
        assert (meta["url"], meta["first_seen_at"]) == (ACTIVITY_URL, "2020-01-01")
        assert set(store.load_shots()["ball_type"]) == {"Custom"}
        assert store.hidden_shots(ACTIVITY_ID).empty


def test_refresh_replaces_visible_snapshot_and_retains_local_hides(tmp_path, primary_report):
    primary_report = copy.deepcopy(primary_report)
    ingest(SHARE_URL, tmp_path, API, make_post(primary_report))
    store = Store(tmp_path / "shotledger.db")
    strokes = primary_report["StrokeGroups"][0]["Strokes"]
    deleted, upstream, local = [s["Id"] for s in strokes[:3]]
    store.hide_shots(REPORT_ID, [local])
    strokes.pop(0)
    primary_report["Settings"]["HiddenShots"] = [upstream]
    for _ in range(2):
        result = ingest(SHARE_URL, tmp_path, API, make_post(primary_report))
        assert result.shot_count == 37  # 40 - 1 upstream-deleted - 1 hidden upstream - 1 hidden local
        assert store.report_metadata()[REPORT_ID]["shot_count"] == 37
        assert not {deleted, upstream, local}.intersection(store.load_shots()["shot_id"])
        assert list(store.hidden_shots(REPORT_ID)["shot_id"]) == [local]


def test_all_upstream_hidden_is_valid_empty_snapshot(tmp_path, primary_report):
    primary_report = copy.deepcopy(primary_report)
    ingest(SHARE_URL, tmp_path, API, make_post(primary_report))
    primary_report["Settings"]["HiddenShots"] = [s["Id"] for g in primary_report["StrokeGroups"]
                                               for s in g["Strokes"]]
    result = ingest(SHARE_URL, tmp_path, API, make_post(primary_report))
    store = Store(tmp_path / "shotledger.db")
    assert result.shot_count == store.visible_shot_count(REPORT_ID) == 0
    assert result.session_date == "2026-12-01"


def test_failed_snapshot_preserves_previous_metadata_raw_and_rows(tmp_path, primary_report):
    primary_report = copy.deepcopy(primary_report)
    ingest(SHARE_URL, tmp_path, API, make_post(primary_report))
    store = Store(tmp_path / "shotledger.db")
    raw = tmp_path / "raw" / f"{REPORT_ID}.json"
    previous = raw.read_bytes(), store.report_metadata()
    primary_report["StrokeGroups"][0]["Strokes"].pop()
    with sqlite3.connect(store.db_path) as conn:
        conn.execute("CREATE TRIGGER reject BEFORE INSERT ON shots BEGIN "
                     "SELECT RAISE(ABORT, 'test failure'); END")
    with pytest.raises(sqlite3.IntegrityError, match="test failure"):
        ingest(SHARE_URL, tmp_path, API, make_post(primary_report))
    assert (raw.read_bytes(), store.report_metadata()) == previous
    assert store.visible_shot_count(REPORT_ID) == 40


def test_competing_snapshots_and_hide_leave_one_committed_view(tmp_path, primary_report):
    ingest(SHARE_URL, tmp_path, API, make_post(primary_report))
    store = Store(tmp_path / 'shotledger.db')
    groups = primary_report['StrokeGroups']
    sid = groups[0]['Strokes'][0]['Id']
    ready = Barrier(3)

    def refresh(selected):
        ready.wait()
        ingest(SHARE_URL, tmp_path, API, make_post(dict(primary_report, StrokeGroups=selected)))

    def hide():
        ready.wait()
        store.hide_shots(REPORT_ID, [sid])

    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(refresh, groups[:2]), pool.submit(refresh, groups[::2]), pool.submit(hide)]
        for future in futures:
            future.result()

    raw = json.loads((tmp_path / 'raw' / f'{REPORT_ID}.json').read_text())
    expected = {s['Id'] for g in raw['StrokeGroups'] for s in g['Strokes']} - {sid}
    assert set(store.load_shots()['shot_id']) == expected
    assert store.report_metadata()[REPORT_ID]['shot_count'] == len(expected)


def test_activity_ref_matching_an_independent_report_does_not_delete_it(tmp_path, primary_report):
    independent = dict(primary_report, Id=ACTIVITY_ID)
    ingest(SHARE_URL.replace(REPORT_ID, ACTIVITY_ID), tmp_path, API, make_post(independent))
    ingest(ACTIVITY_URL, tmp_path, API, make_post(primary_report))
    store = Store(tmp_path / 'shotledger.db')
    assert set(store.report_metadata()) == {ACTIVITY_ID, REPORT_ID}
    assert store.visible_shot_count(ACTIVITY_ID) == 40


@pytest.mark.parametrize('url', [ACTIVITY_URL, SHARE_URL])
def test_rescrape_legacy_activity_before_rebuild_keeps_local_hide(tmp_path, primary_report, url):
    raw = tmp_path / 'raw'
    raw.mkdir()
    (raw / f'{ACTIVITY_ID}.json').write_text(json.dumps(primary_report))
    store = Store(tmp_path / 'shotledger.db')
    store.upsert_report(ACTIVITY_ID, url=ACTIVITY_URL)
    sid = primary_report['StrokeGroups'][0]['Strokes'][0]['Id']
    store.hide_shots(ACTIVITY_ID, [sid])
    result = ingest(url, tmp_path, API, make_post(primary_report))
    assert result.shot_count == 39
    assert set(store.report_metadata()) == {REPORT_ID}
    assert store.shot_row(REPORT_ID, sid) is None


@pytest.mark.parametrize('incoming_has_id', [False, True])
def test_rescrape_migrates_blank_keys_before_replacing_raw(tmp_path, primary_report, incoming_has_id):
    raw = tmp_path / 'raw'
    raw.mkdir()
    previous = copy.deepcopy(primary_report)
    del previous['Id']
    (raw / f'{REPORT_ID}.json').write_text(json.dumps(previous))
    store = Store(tmp_path / 'shotledger.db')
    store.upsert_report(REPORT_ID)
    strokes = previous['StrokeGroups'][0]['Strokes']
    removed, hidden, removed_hidden = [stroke['Id'] for stroke in strokes[:3]]
    store.append_shots([{'report_id': '', 'shot_id': sid, 'club_speed_mph': 90.0}
                        for sid in (removed, 'other')])
    store.hide_shots('', [hidden, removed_hidden, 'other-hide'])
    del strokes[2], strokes[0]
    if incoming_has_id:
        previous['Id'] = REPORT_ID

    for _ in range(2):
        result = ingest(SHARE_URL, tmp_path, API, make_post(previous))
        assert store.shot_row('', removed) is None
        assert store.shot_row('', 'other') is not None
        assert result.shot_count == store.rebuild_from_raw(raw) == 37  # 40 - 2 removed strokes
        assert set(store.hidden_shots(REPORT_ID)['shot_id']) == {hidden, removed_hidden}
        assert list(store.hidden_shots('')['shot_id']) == ['other-hide']
        assert store.shot_row(REPORT_ID, hidden) is None


def test_blocked_commit_does_not_publish_new_snapshot_before_retry(tmp_path, primary_report, monkeypatch):
    ingest(SHARE_URL, tmp_path, API, make_post(primary_report))
    raw = tmp_path / 'raw' / f'{REPORT_ID}.json'
    store = Store(tmp_path / 'shotledger.db')
    updated = dict(primary_report, StrokeGroups=primary_report['StrokeGroups'][:1])
    monkeypatch.setattr(Store, '_conn', lambda self: sqlite3.connect(self.db_path, timeout=.05))
    with sqlite3.connect(store.db_path) as reader:
        reader.execute('BEGIN')
        reader.execute('SELECT * FROM reports').fetchall()
        with pytest.raises(sqlite3.OperationalError, match='locked'):
            ingest(SHARE_URL, tmp_path, API, make_post(updated))
    assert json.loads(raw.read_text()) == primary_report
    assert store.visible_shot_count(REPORT_ID) == 40
    result = ingest(SHARE_URL, tmp_path, API, make_post(updated))
    assert store.visible_shot_count(REPORT_ID) == result.shot_count < 40


def test_ingest_stores_report_and_shots(tmp_path, primary_report):
    result = ingest(
        f"https://web-dynamic-reports.trackmangolf.com/?r={REPORT_ID}&nd_ballType=Premium&nd_altitude=0&nd_temperature=25",
        data_dir=tmp_path, api_url=API, post=make_post(primary_report))
    assert result.report_id == REPORT_ID
    assert result.shot_count == 40
    assert result.session_date == "2026-12-01"
    assert set(result.clubs) == PRIMARY_CLUBS
    assert (tmp_path / "raw" / f"{REPORT_ID}.json").exists()

    from shotledger.store import Store
    shots = Store(tmp_path / "shotledger.db").load_shots()
    assert len(shots) == 40
    reports = Store(tmp_path / "shotledger.db").list_reports()
    assert reports.iloc[0]["shot_count"] == 40
    assert reports.iloc[0]["ball_type"] == "Premium"


def test_ingest_is_idempotent(tmp_path, primary_report):
    url = f"https://web-dynamic-reports.trackmangolf.com/?r={REPORT_ID}"
    ingest(url, data_dir=tmp_path, api_url=API, post=make_post(primary_report))
    ingest(url, data_dir=tmp_path, api_url=API, post=make_post(primary_report))
    from shotledger.store import Store
    assert len(Store(tmp_path / "shotledger.db").load_shots()) == 40


def test_ingest_skips_missing_speed_but_preserves_raw_report(tmp_path, primary_report):
    primary_report = copy.deepcopy(primary_report)
    skipped = primary_report["StrokeGroups"][0]["Strokes"][0]["Id"]
    primary_report["StrokeGroups"][0]["Strokes"][0]["Measurement"].pop("ClubSpeed")
    result = ingest(SHARE_URL, tmp_path, API, make_post(primary_report))
    store = Store(tmp_path / "shotledger.db")
    assert result.shot_count == 39
    assert skipped not in set(store.load_shots()["shot_id"])
    assert json.loads((tmp_path / "raw" / f"{REPORT_ID}.json").read_text()) == primary_report


def test_ingest_archives_raw_json_to_archive_dir(tmp_path, primary_report):
    archive = tmp_path / "vault"
    ingest(f"https://web-dynamic-reports.trackmangolf.com/?r={REPORT_ID}",
           data_dir=tmp_path, api_url=API, post=make_post(primary_report),
           archive_dir=archive)
    archived = archive / f"{REPORT_ID}.json"
    assert archived.exists()
    assert json.loads(archived.read_text()) == primary_report


def test_ingest_creates_missing_archive_dir(tmp_path, primary_report):
    archive = tmp_path / "nested" / "vault"
    ingest(f"https://web-dynamic-reports.trackmangolf.com/?r={REPORT_ID}",
           data_dir=tmp_path, api_url=API, post=make_post(primary_report),
           archive_dir=archive)
    assert (archive / f"{REPORT_ID}.json").exists()


def test_ingest_without_archive_dir_writes_nothing_extra(tmp_path, primary_report):
    ingest(f"https://web-dynamic-reports.trackmangolf.com/?r={REPORT_ID}",
           data_dir=tmp_path, api_url=API, post=make_post(primary_report))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["raw", "shotledger.db"]


def test_unwritable_archive_dir_does_not_fail_ingest(tmp_path, primary_report, capsys):
    # A filled-up NAS must not cost us the scrape: data_dir is the source of truth.
    blocker = tmp_path / "blocked"
    blocker.write_text("not a directory")
    result = ingest(f"https://web-dynamic-reports.trackmangolf.com/?r={REPORT_ID}",
                    data_dir=tmp_path, api_url=API, post=make_post(primary_report),
                    archive_dir=blocker / "vault")
    assert result.shot_count == 40
    assert (tmp_path / "raw" / f"{REPORT_ID}.json").exists()
    assert "could not archive" in capsys.readouterr().err.lower()


def test_archive_dir_written_on_reingest(tmp_path, primary_report):
    url = f"https://web-dynamic-reports.trackmangolf.com/?r={REPORT_ID}"
    archive = tmp_path / "vault"
    ingest(url, data_dir=tmp_path, api_url=API, post=make_post(primary_report),
           archive_dir=archive)
    (archive / f"{REPORT_ID}.json").unlink()
    ingest(url, data_dir=tmp_path, api_url=API, post=make_post(primary_report),
           archive_dir=archive)
    assert (archive / f"{REPORT_ID}.json").exists()


def test_ingest_bad_url_raises_before_network(tmp_path, primary_report):
    calls = []
    with pytest.raises(IngestError):
        ingest("https://example.com/nope", data_dir=tmp_path, api_url=API,
               post=make_post(primary_report, calls=calls))
    assert calls == []  # no network attempt
    assert not (tmp_path / "raw").exists() or not list((tmp_path / "raw").glob("*.json"))


def test_ingest_fetch_failure_writes_nothing(tmp_path, primary_report):
    with pytest.raises(IngestError):
        ingest(f"https://web-dynamic-reports.trackmangolf.com/?r={REPORT_ID}",
               data_dir=tmp_path, api_url=API, post=make_post({}, status=404))
    assert not (tmp_path / "raw").exists() or not list((tmp_path / "raw").glob("*.json"))
    db = tmp_path / "shotledger.db"
    if db.exists():  # store may create the schema, but no shots
        from shotledger.store import Store
        assert Store(db).load_shots().empty
