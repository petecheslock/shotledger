"""Shared fixtures: everything real comes from the private raw archive.

There is no committed sample report any more. The reports under `<repo>/raw`
are the fixtures — checksum-verified against
`tests/raw_archive_manifest.json` and copied into per-test temp
stores (see `tests/raw_archive.py`), so `data/shotledger.db` and `raw/`
themselves are never written. Without the archive every raw-backed test skips
with an explicit reason (and a loud conftest error line); nothing here ever
touches the network or an external database.
"""

import pytest

import raw_archive
from raw_archive import REPORT_ID, share_url  # noqa: F401  (re-exported)

ARCHIVE_PRESENT = raw_archive.archive_available()
archive = raw_archive.load_archive() if ARCHIVE_PRESENT else None

PRIMARY_ID = REPORT_ID
ACTIVITY_ID = raw_archive.ACTIVITY_ID
SHARE_URL = share_url(REPORT_ID)
ACTIVITY_URL = share_url(ACTIVITY_ID, kind="activity")

if not ARCHIVE_PRESENT:
    print(f"\nconftest: WARNING — {raw_archive.SKIP_REASON}")


def pytest_collection_modifyitems(items):
    """Skip explicitly — never fail — when the private archive is absent.

    Every test in the suite is raw-backed (the archive is the fixture); on a
    machine without `raw/` the whole run skips with one clear reason instead
    of pretending to pass.
    """
    if ARCHIVE_PRESENT:
        return
    skip = pytest.mark.skip(reason=raw_archive.SKIP_REASON)
    for item in items:
        item.add_marker(skip)


@pytest.fixture
def primary_report():
    """A mutable deep copy of the primary report (40 shots, 2026-12-01)."""
    return archive.payload("primary_report")


@pytest.fixture
def raw():
    """The verified archive: payloads, stable handles, shot-count oracles."""
    return archive


@pytest.fixture
def archived_store(tmp_path):
    """A Store over an isolated data dir whose `raw/` holds copies of real reports.

    Call as `build(data_dir=..., handles=(...))` — the default data dir is this
    test's own `tmp_path`, so two store fixtures in one test can each pass a
    distinct directory. Handles (or raw ids) stage just those reports; with no
    handles the whole archive is staged. Shots are parsed from the copies.
    """
    import json

    from shotledger.parser import parse_report
    from shotledger.store import Store

    def build(data_dir=None, handles=(), seed_shots=True):
        data_dir = data_dir or tmp_path
        raw_dir = archive.copy_into(data_dir, list(handles) or None)
        store = Store(data_dir / "shotledger.db")
        if seed_shots:
            for path in sorted(raw_dir.glob("*.json")):
                payload = json.loads(path.read_text())
                report_id = str(payload.get("Id") or path.stem)
                rows = parse_report(payload)
                dates = {row["session_date"] for row in rows}
                store.upsert_report(
                    report_id,
                    session_date=sorted(dates)[0] if dates else None,
                    shot_count=len(rows))
                store.append_shots(rows)
        return store
    return build

