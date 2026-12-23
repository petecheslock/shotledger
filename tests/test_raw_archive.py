"""The raw-archive integrity gate: the suite's contract with the private data.

These tests pin the guarantees `tests/raw_archive.py` provides — that the
archive matches its checksum manifest, that stable handles still name the
reports they should, and that nothing a test does can reach `raw/` or the
user's `data/shotledger.db`. They are the replacement for trusting a committed
fixture: the tests now trust a manifest.
"""

import json
import shutil

import pytest

import raw_archive


@pytest.fixture(scope="session")
def archive_mtime_snapshot():
    """(mtime_ns, size) per archive file, before the suite mutates temp stores."""
    return {p.name: (p.stat().st_mtime_ns, p.stat().st_size)
            for p in raw_archive.RAW_DIR.glob("*.json")}


def test_manifest_matches_the_archive_bytes():
    """Every file: exact size and sha256 as recorded in the manifest."""
    payloads = raw_archive.verify_integrity()
    assert len(payloads) == 23


def test_manifest_is_exactly_the_archive_inventory():
    entries = raw_archive.manifest_entries()
    assert len(entries) == 23
    for entry in entries:
        assert entry["file"].endswith(".json")
        assert len(entry["sha256"]) == 64
        path = raw_archive.RAW_DIR / entry["file"]
        assert path.is_file(), f"{entry['file']} listed but missing from raw/"
    on_disk = {p.name for p in raw_archive.RAW_DIR.glob("*.json")}
    assert on_disk == {entry["file"] for entry in entries}


def test_archive_parses_to_the_expected_shot_total(raw):
    """429 importable shots — the research snapshot's number, now an oracle."""
    assert raw.total_shots == raw_archive.EXPECTED_TOTAL_SHOTS
    assert all(count > 0 for count in raw.shot_counts.values())


def test_stable_handles_name_the_reports_they_promise(raw):
    assert raw.resolve("primary_report") == raw_archive.REPORT_ID
    assert raw.shot_count("primary_report") == 40
    assert raw.shot_count("activity_report") == 23
    assert raw.shot_count("largest_report") == 70
    primary = raw.raw("primary_report")
    assert primary["Id"] == raw_archive.REPORT_ID
    dates = {stroke["Time"][:10]
             for group in primary["StrokeGroups"] for stroke in group["Strokes"]}
    assert dates == {"2026-12-01"}


def test_activity_handle_is_a_real_activity_link(raw):
    """The archived activity's payload id equals its activity id: the `?a=`
    link is self-consistent, as the ingest tests rely on."""
    report_id = raw.resolve("activity_report")
    assert raw.raw("activity_report")["Id"] == report_id
    url = raw_archive.share_url(report_id, kind="activity")
    assert url.startswith("https://web-dynamic-reports.trackmangolf.com/?a=")
    assert raw_archive.share_url(report_id) == raw_archive.share_url(report_id, "share")


def test_copy_into_is_a_faithful_isolated_clone(tmp_path, raw, archive_mtime_snapshot):
    """Temp stores get byte-identical copies; the archive stays untouched."""
    raw_dir = raw.copy_into(tmp_path)
    written = sorted(raw_dir.glob("*.json"))
    assert len(written) == 23
    for path in written:
        original = raw_archive.RAW_DIR / path.name
        assert path.read_bytes() == original.read_bytes()
    # mutate the copy: the archive must not notice
    victim = raw_dir / f"{raw_archive.REPORT_ID}.json"
    victim.write_text("tampered")
    assert (raw_archive.RAW_DIR / f"{raw_archive.REPORT_ID}.json").read_text() != "tampered"
    again = {p.name: (p.stat().st_mtime_ns, p.stat().st_size)
             for p in raw_archive.RAW_DIR.glob("*.json")}
    assert again == archive_mtime_snapshot
    raw_archive.verify_integrity()  # still byte-perfect after the copy experiment


def test_payload_fixture_copies_cannot_leak_into_the_session_archive(raw):
    copy = raw.payload("primary_report")
    copy["StrokeGroups"] = []
    assert raw.raw("primary_report")["StrokeGroups"]  # session copy intact
    assert raw.shot_count("primary_report") == 40


def test_the_users_data_directory_is_never_the_test_store(tmp_path):
    """Guard rail for every fixture: stores are built under temp dirs, and the
    user's real `data/shotledger.db` (when present) is never opened for write
    by any of that machinery — this is the isolation every other test relies
    on, asserted once on the machinery itself."""
    from shotledger.store import Store
    store = Store(tmp_path / "shotledger.db")
    store.upsert_report("x", shot_count=0)
    live = raw_archive.REPO_ROOT / "data" / "shotledger.db"
    assert tmp_path in store.db_path.parents
    if live.exists():
        assert live != store.db_path


def test_integrity_gate_detects_a_swapped_file(tmp_path, monkeypatch):
    """The gate must fail loudly on tampered personal data, not run on it."""
    original = raw_archive.RAW_DIR / "0bbdee25-26d0-43c7-9d85-45c875bd0b10.json"
    # same inventory as the manifest, but one file's bytes swapped out
    fake = tmp_path / "raw"
    fake.mkdir()
    for entry in raw_archive.manifest_entries():
        shutil.copyfile(raw_archive.RAW_DIR / entry["file"], fake / entry["file"])
    swapped = json.loads(original.read_text())
    swapped["StrokeGroups"] = []
    # pad to the same length: the size gate alone must not be what catches it
    padded = json.dumps(swapped)
    padded += " " * (original.stat().st_size - len(padded))
    (fake / original.name).write_text(padded)
    monkeypatch.setattr(raw_archive, "RAW_DIR", fake)
    with pytest.raises(AssertionError, match="sha256"):
        raw_archive.verify_integrity()
    # and a missing report is caught too, even when the bytes of the rest match
    (fake / original.name).write_bytes(original.read_bytes())
    (fake / "1578cda9-e3ec-f111-972e-1cce5195beeb.json").unlink()
    with pytest.raises(AssertionError, match="inventory differs"):
        raw_archive.verify_integrity()
