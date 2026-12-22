"""Shared scrape-and-store flow behind the web app's ingest API."""

import json
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

from .clubs import sort_clubs
from .parser import parse_snapshot
from .scraper import fetch_report, ReportFetchError
from .store import snapshot_date, Store
from .urlutil import parse_share_url, ReportRef


class IngestError(Exception):
    """User-facing failure during scrape-and-store."""


@dataclass
class IngestResult:
    report_id: str
    shot_count: int
    session_date: str
    clubs: list = field(default_factory=list)
    url: str = ""
    mirror_path: Path | None = None


def ingest(share_url: str, data_dir: Path, api_url: str | None = None,
           post=None, archive_dir: Path | None = None,
           mirror: bool | None = None) -> IngestResult:
    """Fetch a report and replace its local snapshot.

    Nothing is written unless fetch + parse fully succeed, so a failed
    scrape leaves the database and raw archive untouched. Idempotent:
    re-ingesting a report reflects upstream deletions and preserves local hides.

    `archive_dir` additionally writes the verbatim raw JSON outside `data_dir`,
    for long-term storage on separate media. Failures there are reported on
    stderr but never lose the scrape.

    `mirror` additionally saves a page that opens the report in TrackMan's own UI
    from your local JSON, after the share link stops working (see `mirror.py`).
    Left as None, it follows `SHOTLEDGER_MIRROR` — on against the real TrackMan
    API, off against a mock, so tests never fetch the internet.
    """
    if mirror is None:
        from .config import mirror_enabled
        mirror = mirror_enabled(api_url)
    try:
        ref: ReportRef = parse_share_url(share_url)
    except ValueError as exc:
        raise IngestError(str(exc)) from exc
    try:
        payload = fetch_report(ref, post=post, api_url=api_url)
    except ReportFetchError as exc:
        raise IngestError(str(exc)) from exc

    try:
        shots = parse_snapshot(payload, ball_type=ref.ball_type,
                               altitude=ref.altitude, temperature=ref.temperature)
    except ValueError as exc:
        raise IngestError(f"Report {ref.report_id}: {exc}") from exc
    session_date = snapshot_date(shots, payload)
    report_id = str(payload.get("Id") or ref.report_id)
    for key in (report_id, ref.report_id):
        if not key or Path(key).name != key or '\\' in key or '\x00' in key:
            raise IngestError("Invalid report id in the fetched report.")

    data_dir = Path(data_dir)
    raw_dir = data_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_json = json.dumps(payload)
    live_url = share_url.strip()
    store = Store(data_dir / "shotledger.db")
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with store.ingest_snapshot(report_id, ref, shots, payload, live_url,
                               fetched_at, session_date) as (count, clubs):
        _write_raw(raw_dir / f"{report_id}.json", raw_json)
        if archive_dir:
            _archive(Path(archive_dir), report_id, raw_json)

    mirror_path = _mirror(data_dir, report_id, payload) if mirror else None
    return IngestResult(
        report_id=report_id, shot_count=count, session_date=session_date,
        clubs=sort_clubs(clubs), url=live_url,
        mirror_path=mirror_path)


def _write_raw(path, raw_json):
    tmp = NamedTemporaryFile(dir=path.parent, delete=False, mode="w")
    staged = Path(tmp.name)
    try:
        with tmp:
            tmp.write(raw_json)
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)


def _mirror(data_dir: Path, report_id: str, payload: dict):
    """Best-effort offline copy of the report page.

    A scrape is already committed when this runs, and the mirror is regenerable
    from the raw JSON at any time (the Mirrors page rebuilds it), so warn and move on.
    The warning goes to stdout, not stderr: the dashboard shows this flow's output
    in the browser, and `ingest` is called from request handlers where the stderr
    stream may already be gone.
    """
    from .mirror import mirror_report
    try:
        return mirror_report(report_id, payload, data_dir)
    except Exception as exc:  # noqa: BLE001 - never lose a scrape to the mirror
        print(f"warning: could not mirror report {report_id}: {exc}", flush=True)
        return None


def _archive(archive_dir: Path, report_id: str, raw_json: str) -> None:
    """An unavailable long-term archive must not prevent the local scrape."""
    try:
        archive_dir.mkdir(parents=True, exist_ok=True)
        _write_raw(archive_dir / f"{report_id}.json", raw_json)
    except OSError as exc:
        print(f"warning: could not archive report {report_id} to {archive_dir}: {exc}",
              file=sys.stderr)
