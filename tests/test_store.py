import sqlite3

import pandas as pd
import pytest

from shotledger.store import Store

# Minimal synthetic rows for the pure store plumbing (date/scope filters,
# schema migration): no real session data is needed for those, and every
# behaviour that touches report content is covered against the raw archive.
def shot(shot_id, club="7 Iron", date="2026-12-01", carry=150.0, side=0.0,
         report="r1", spin=5000.0, club_speed=90.0):
    return {
        "report_id": report, "shot_id": shot_id, "session_date": date,
        "shot_time": f"{date}T10:00:00+00:00", "club": club, "ball_type": "Premium",
        "carry_yd": carry, "total_yd": carry + 5,
        "carry_side_yd": side, "total_side_yd": side + 1,
        "club_speed_mph": club_speed, "ball_speed_mph": 130.0, "spin_rate_rpm": spin,
        "launch_angle": 15.0, "dynamic_loft": 28.0, "face_angle": 0.0, "club_path": 0.0,
        "face_to_path": 0.0, "attack_angle": -2.0, "smash_factor": 1.48,
        "hang_time_s": 6.0, "impact_height": 0.0, "impact_offset": 0.0,
    }


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "shotledger.db")


def test_append_and_load_roundtrip(store):
    rows = [shot("a"), shot("b"), shot("c", club="PW")]
    store.upsert_report("r1", url="http://x", fetched_at="2026-12-01T12:00:00",
                        session_date="2026-12-01", ball_type="Premium",
                        altitude=0.0, temperature=25.0, shot_count=3)
    store.append_shots(rows)
    df = store.load_shots()
    assert len(df) == 3
    assert set(df["club"]) == {"7 Iron", "PW"}
    assert df["carry_yd"].sum() == 450.0


def test_open_current_database_during_an_existing_read_transaction(store, monkeypatch):
    monkeypatch.setattr(Store, '_conn', lambda self: sqlite3.connect(self.db_path, timeout=.05))
    with sqlite3.connect(store.db_path) as reader:
        reader.execute('BEGIN')
        reader.execute('SELECT * FROM reports').fetchall()
        assert Store(store.db_path).load_shots().empty


def test_reappend_same_report_is_idempotent(store):
    rows = [shot("a"), shot("b")]
    store.append_shots(rows)
    store.append_shots(rows)  # e.g. user re-scraped same URL
    assert len(store.load_shots()) == 2


def test_scope_latest_returns_only_newest_session(store):
    store.append_shots([shot("a", date="2026-11-01"), shot("b", date="2026-12-01")])
    df = store.load_shots(scope="latest")
    assert list(df["shot_id"]) == ["b"]


def test_scope_since_filters_by_date(store):
    store.append_shots([shot("a", date="2026-05-01"), shot("b", date="2026-11-01"),
                        shot("c", date="2026-12-01")])
    df = store.load_shots(scope="since", since="2026-11-01")
    assert set(df["shot_id"]) == {"b", "c"}


def test_scope_since_accepts_relative_window(store):
    from datetime import datetime, timedelta, timezone
    today = datetime.now(timezone.utc).date()
    recent = (today - timedelta(days=3)).isoformat()
    old = (today - timedelta(days=400)).isoformat()
    store.append_shots([shot("a", date=old), shot("b", date=recent)])
    df = store.load_shots(scope="since", since="30d")
    assert set(df["shot_id"]) == {"b"}


def test_invalid_since_raises(store):
    with pytest.raises(ValueError):
        store.load_shots(scope="since", since="last week")
    with pytest.raises(ValueError, match="requires a since"):
        store.load_shots(scope="since")


def test_rebuild_from_raw_dir(tmp_path):
    import json
    raw = tmp_path / "raw"
    raw.mkdir()
    # a tiny valid report payload
    payload = {
        "Id": "rep-x",
        "StrokeGroups": [{
            "Date": "2026-12-01", "Club": "7Iron", "Ball": "Premium",
            "Strokes": [{
                "Id": "s1", "Time": "2026-12-01T10:00:00", "Club": "7Iron",
                "Ball": "Premium",
                "Measurement": {"Carry": 140.0, "Total": 150.0, "CarrySide": 2.0,
                                 "TotalSide": 3.0, "ClubSpeed": 34.0, "BallSpeed": 50.0,
                                 "SpinRate": 5200.0},
            }],
        }],
        "Settings": {"HiddenShots": []},
        "Environment": {"Altitude": 0, "Temperature": 25},
        "Groups": [],
    }
    (raw / "rep-x.json").write_text(json.dumps(payload))
    store = Store(tmp_path / "shotledger.db")
    count = store.rebuild_from_raw(raw)
    assert count == 1
    df = store.load_shots()
    assert df.iloc[0]["club"] == "7 Iron"
    assert df.iloc[0]["carry_yd"] == pytest.approx(153.11, abs=0.01)


def test_store_load_shots_returns_dataframe_with_numeric_dtypes(store):
    store.append_shots([shot("a")])
    df = store.load_shots()
    assert isinstance(df, pd.DataFrame)
    assert str(df["carry_yd"].dtype).startswith("float")


@pytest.mark.parametrize("bad_speed", [None, float("nan"), float("inf"), "invalid"])
def test_append_skips_missing_club_speed(store, bad_speed):
    """The storage chokepoint also enforces the import contract."""
    store.append_shots([shot("a", club_speed=bad_speed), shot("b", club_speed=90.0)])
    assert list(store.load_shots()["shot_id"]) == ["b"]
    assert store.load_shots().iloc[0]["club_speed_mph"] == 90.0


def test_unhide_does_not_restore_shot_with_missing_speed(store, primary_report, raw_dir):
    rid = primary_report["Id"]
    rows = report_rows(primary_report)
    seed(store, rows, rid)
    sid = rows[0]["shot_id"]
    store.hide_shots(rid, [sid])
    payload = json.loads((raw_dir / f"{rid}.json").read_text())
    first = payload["StrokeGroups"][0]["Strokes"][0]
    first["Measurement"].pop("ClubSpeed")
    (raw_dir / f"{rid}.json").write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="not found"):
        store.unhide_shots(rid, [sid], raw_dir.parent)
    assert store.visible_shot_count(rid) == len(rows) - 1


def test_rebuild_skips_nan_club_speed(tmp_path, primary_report):
    """A club speed of NaN causes the shot to be skipped on rebuild."""
    raw = tmp_path / "raw"
    raw.mkdir()
    report = json.loads(json.dumps(primary_report))  # deep copy: NaN as float survives
    first_id = report["StrokeGroups"][0]["Strokes"][0]["Id"]
    report["StrokeGroups"][0]["Strokes"][0]["Measurement"]["ClubSpeed"] = float("nan")
    # write the raw JSON the way TrackMan's API does it: a bare NaN literal
    (raw / f"{report['Id']}.json").write_text(json.dumps(report))
    store = Store(tmp_path / "shotledger.db")
    store.upsert_report(report["Id"], session_date="2026-12-01", ball_type="Premium",
                        altitude=0.0, temperature=25.0, shot_count=40)
    assert store.rebuild_from_raw(raw) == 39
    with sqlite3.connect(store.db_path) as conn:
        speeds = dict(conn.execute("SELECT shot_id, club_speed_mph FROM shots"))
    assert first_id not in speeds
    assert all(v is not None and v > 0 for v in speeds.values())


def test_old_database_is_migrated_in_place(tmp_path):
    """A pre-extension DB gets new columns added and facility dropped."""
    import sqlite3
    db = tmp_path / "shotledger.db"
    conn = sqlite3.connect(db)
    conn.execute("""CREATE TABLE shots (
        report_id TEXT NOT NULL, shot_id TEXT NOT NULL, session_date TEXT,
        shot_time TEXT, club TEXT, ball_type TEXT, facility TEXT,
        carry_yd REAL, total_yd REAL, carry_side_yd REAL, total_side_yd REAL,
        club_speed_mph REAL, ball_speed_mph REAL, spin_rate_rpm REAL,
        launch_angle REAL, dynamic_loft REAL, face_angle REAL, club_path REAL,
        face_to_path REAL, attack_angle REAL, smash_factor REAL, hang_time_s REAL,
        impact_height REAL, impact_offset REAL,
        PRIMARY KEY (report_id, shot_id))""")
    conn.execute("INSERT INTO shots (report_id, shot_id, club, carry_yd, facility) "
                 "VALUES ('r', 's', '7 Iron', 150.0, 'Old Range')")
    conn.commit()
    conn.close()

    store = Store(db)  # opening triggers migration
    cols = {c: None for c in store.load_shots().columns}
    assert "curve" in cols and "landing_angle" in cols and "tee_position_z" in cols
    assert "facility" not in cols
    row = store.load_shots().iloc[0]
    assert row["carry_yd"] == 150.0  # data preserved through migration


# ---------------------------------------------------------------------------
# hide / unhide (tombstones)
# ---------------------------------------------------------------------------

import json


@pytest.fixture
def raw_dir(tmp_path, primary_report):
    """data/raw holding the real report, exactly as a scrape left it."""
    d = tmp_path / "raw"
    d.mkdir()
    (d / f"{primary_report['Id']}.json").write_text(json.dumps(primary_report))
    return d


def report_rows(primary_report):
    """The archive report parsed into shot rows (all 40 importable)."""
    from shotledger.parser import parse_report
    return parse_report(primary_report, ball_type="Premium", altitude=0.0, temperature=25.0)


def seed(store, rows, rid):
    store.upsert_report(rid, session_date="2026-12-01", ball_type="Premium",
                        altitude=0.0, temperature=25.0, shot_count=len(rows))
    store.append_shots(rows)


def test_hide_removes_rows_and_tombstones(store, primary_report):
    rid = primary_report["Id"]
    rows = report_rows(primary_report)
    seed(store, rows, rid)
    ids = sorted(r["shot_id"] for r in rows)[:3]

    assert store.hide_shots(rid, ids) == 3
    assert store.visible_shot_count(rid) == len(rows) - 3
    assert set(store.hidden_shots(rid)["shot_id"]) == set(ids)
    assert store.list_reports().iloc[0]["shot_count"] == len(rows) - 3
    for sid in ids:
        assert store.shot_row(rid, sid) is None


def test_hide_is_idempotent(store, primary_report):
    rid = primary_report["Id"]
    rows = report_rows(primary_report)
    seed(store, rows, rid)
    ids = sorted(r["shot_id"] for r in rows)[:2]
    store.hide_shots(rid, ids)
    store.hide_shots(rid, ids + ["unknown-id"])   # tolerated; tombstones are the definition
    assert len(store.hidden_shots(rid)) == 3      # 2 real + 1 unknown
    assert store.visible_shot_count(rid) == len(rows) - 2


def test_append_skips_tombstoned_rows(store, primary_report):
    """Re-scrape / re-append must never resurrect a hidden shot."""
    rid = primary_report["Id"]
    rows = report_rows(primary_report)
    seed(store, rows, rid)
    ids = sorted(r["shot_id"] for r in rows)[:4]
    store.hide_shots(rid, ids)
    store.append_shots(rows)                      # e.g. a re-scrape
    assert store.visible_shot_count(rid) == len(rows) - 4
    assert len(store.hidden_shots(rid)) == 4


def test_rebuild_from_raw_respects_tombstones(store, primary_report, raw_dir):
    rid = primary_report["Id"]
    rows = report_rows(primary_report)
    seed(store, rows, rid)
    ids = sorted(r["shot_id"] for r in rows)[:2]
    store.hide_shots(rid, ids)
    total = store.rebuild_from_raw(raw_dir)
    assert total == len(rows) - 2
    assert store.visible_shot_count(rid) == len(rows) - 2
    assert store.list_reports().iloc[0]["shot_count"] == len(rows) - 2


def test_unhide_restores_exact_rows(store, primary_report, raw_dir):
    rid = primary_report["Id"]
    rows = report_rows(primary_report)
    seed(store, rows, rid)
    ids = sorted(r["shot_id"] for r in rows)[:3]
    original = {r["shot_id"]: r for r in rows if r["shot_id"] in ids}

    store.hide_shots(rid, ids)
    assert store.unhide_shots(rid, ids, raw_dir.parent) == 3
    assert store.visible_shot_count(rid) == len(rows)
    assert store.list_reports().iloc[0]["shot_count"] == len(rows)
    assert store.hidden_shots(rid).empty
    for sid, want in original.items():
        got = store.shot_row(rid, sid)
        assert got is not None
        for key, value in want.items():
            if got[key] == value:
                continue
            assert abs(float(got[key]) - float(value)) < 1e-9, (sid, key)


def test_unhide_unknown_shot_raises(store, primary_report, raw_dir):
    rid = primary_report["Id"]
    seed(store, report_rows(primary_report), rid)
    with pytest.raises(ValueError, match="not found"):
        store.unhide_shots(rid, ["not-a-shot"], raw_dir.parent)


def test_unhide_failure_keeps_tombstone_and_can_retry(store, primary_report, raw_dir):
    rid = primary_report['Id']
    rows = report_rows(primary_report)
    sid = rows[0]['shot_id']
    seed(store, rows, rid)
    store.hide_shots(rid, [sid])
    with sqlite3.connect(store.db_path) as conn:
        conn.execute("CREATE TRIGGER reject BEFORE INSERT ON shots BEGIN "
                     "SELECT RAISE(ABORT, 'test failure'); END")
    with pytest.raises(sqlite3.IntegrityError):
        store.unhide_shots(rid, [sid], raw_dir.parent)
    assert list(store.hidden_shots(rid)['shot_id']) == [sid]
    assert store.report_metadata()[rid]['shot_count'] == len(rows) - 1
    with sqlite3.connect(store.db_path) as conn:
        conn.execute('DROP TRIGGER reject')
    assert store.unhide_shots(rid, [sid], raw_dir.parent) == 1


def test_no_payload_id_uses_archive_key_even_after_unhide(store, primary_report, raw_dir):
    rid = primary_report['Id']
    payload = dict(primary_report)
    del payload['Id']
    (raw_dir / f'{rid}.json').write_text(json.dumps(payload))
    # Older imports wrote a blank report_id on all of these shots.
    store.append_shots(report_rows(payload))
    sid = payload['StrokeGroups'][0]['Strokes'][0]['Id']
    assert store.rebuild_from_raw(raw_dir) == 40
    store.hide_shots(rid, [sid])
    store.unhide_shots(rid, [sid], raw_dir.parent)
    assert set(store.load_shots()['report_id']) == {rid}


def test_rebuild_migrates_only_unambiguous_blank_key_tombstones(store, primary_report, raw_dir):
    rid = primary_report['Id']
    payload = dict(primary_report)
    del payload['Id']
    (raw_dir / f'{rid}.json').write_text(json.dumps(payload))
    strokes = payload['StrokeGroups'][0]['Strokes']
    shared, local = [s['Id'] for s in strokes[:2]]
    other = dict(payload, StrokeGroups=[dict(payload['StrokeGroups'][0], Strokes=strokes[:1])])
    (raw_dir / 'other.json').write_text(json.dumps(other))
    store.hide_shots('', [shared, local])
    for _ in range(2):
        store.rebuild_from_raw(raw_dir)
        assert list(store.hidden_shots(rid)['shot_id']) == [local]
        assert store.shot_row(rid, local) is None
        assert list(store.hidden_shots('')['shot_id']) == [shared]
        assert store.hidden_shots('other').empty


def test_unhide_without_raw_json_raises(store, primary_report):
    rid = primary_report["Id"]
    seed(store, report_rows(primary_report), rid)
    store.hide_shots(rid, ["a"])
    with pytest.raises(FileNotFoundError):
        store.unhide_shots(rid, ["a"], store.db_path.parent)  # no raw/ here


# ---------------------------------------------------------------------------
# date-range filters
# ---------------------------------------------------------------------------

def test_date_from_and_to_are_inclusive(store):
    store.append_shots([shot("a", date="2026-01-05"), shot("b", date="2026-03-05"),
                        shot("c", date="2026-06-05"), shot("d", date="2026-09-01")])
    df = store.load_shots(date_from="2026-03-05", date_to="2026-06-05")
    assert set(df["shot_id"]) == {"b", "c"}
    assert set(store.load_shots(date_from="2026-06-05")["shot_id"]) == {"c", "d"}
    assert set(store.load_shots(date_to="2026-03-05")["shot_id"]) == {"a", "b"}


def test_date_range_stacks_with_club_but_rejects_latest_scope(store):
    store.append_shots([shot("a", date="2026-01-05"), shot("b", date="2026-06-05"),
                        shot("c", date="2026-07-05", club="PW")])
    assert set(store.load_shots(date_from="2026-06-01",
                                date_to="2026-06-30")["shot_id"]) == {"b"}
    assert set(store.load_shots(date_from="2026-06-01", club="PW")["shot_id"]) == {"c"}
    with pytest.raises(ValueError, match="latest"):
        store.load_shots(scope="latest", date_from="2026-06-01",
                         date_to="2026-06-30")


def test_empty_string_bounds_are_ignored(store):
    store.append_shots([shot("a", date="2026-01-05"), shot("b", date="2026-06-05")])
    assert len(store.load_shots(date_from="", date_to="")) == 2


def test_invalid_range_dates_raise(store):
    for kwargs in ({"date_from": "05-01-2026"}, {"date_to": "soon"}):
        with pytest.raises(ValueError, match="Invalid"):
            store.load_shots(**kwargs)


def test_reversed_range_raises(store):
    with pytest.raises(ValueError, match="reversed"):
        store.load_shots(date_from="2026-12-01", date_to="2026-01-01")
    with pytest.raises(ValueError, match="Invalid"):
        store.load_shots(date_from=20260101)


def test_legacy_since_and_explicit_from_must_agree(store):
    store.append_shots([shot("a", date="2026-01-01"), shot("b", date="2026-06-01")])
    matching = store.load_shots(scope="all", since="2026-01-01",
                                date_from="2026-01-01")
    assert set(matching["shot_id"]) == {"a", "b"}

    with pytest.raises(ValueError, match="must match"):
        store.load_shots(since="2026-02-01", date_from="2026-01-01")


def test_legacy_since_overrides_all_and_unknown_alias_is_rejected(store):
    store.append_shots([shot("a", date="2026-01-01"), shot("b", date="2026-06-01")])
    recent = store.load_shots(scope="all", since="2026-02-01")
    assert list(recent["shot_id"]) == ["b"]

    with pytest.raises(ValueError, match="latest"):
        store.load_shots(scope="latest", since="2026-02-01")
    with pytest.raises(ValueError, match="Unknown scope"):
        store.load_shots(scope="all-time")


def test_unusable_archive_cannot_erase_last_valid_snapshot(tmp_path, primary_report):
    import json

    raw = tmp_path / "raw"
    raw.mkdir()
    path = raw / f"{primary_report['Id']}.json"
    path.write_text(json.dumps(primary_report))
    store = Store(tmp_path / "shotledger.db")
    assert store.rebuild_from_raw(raw) == 40
    path.write_text(json.dumps({"Id": primary_report['Id'], "StrokeGroups": [{"Club": "PW"}]}))
    with pytest.raises(ValueError, match="snapshot"):
        store.rebuild_from_raw(raw)
    assert store.visible_shot_count(primary_report["Id"]) == 40
