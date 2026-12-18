"""Shared scrape-and-store flow behind the web app's ingest API."""

import json
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from .archive import STATUS_ALIVE
from .clubs import sort_clubs
from .parser import parse_report
from .scraper import fetch_report, ReportFetchError
from .store import Store
from .urlutil import live_share_url, parse_share_url, ReportRef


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
    """Fetch a share report and append it to the database.

    Nothing is written unless fetch + parse fully succeed, so a failed
    scrape leaves the database and raw archive untouched. Idempotent:
    re-ingesting a report updates the same rows.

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

    shots = parse_report(payload, ball_type=ref.ball_type,
                         altitude=ref.altitude, temperature=ref.temperature)
    if not shots:
        raise IngestError(f"Report {ref.report_id} contained no usable shots.")
    session_date = max((s["session_date"] for s in shots if s["session_date"]), default="")

    data_dir = Path(data_dir)
    raw_dir = data_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_json = json.dumps(payload)
    (raw_dir / f"{ref.report_id}.json").write_text(raw_json)
    if archive_dir:
        _archive(Path(archive_dir), ref.report_id, raw_json)

    # The payload knows its own canonical id, which can differ from the id in the
    # link you were given. Save the link that actually opens this report, and keep
    # the scraped id as the key your archive files are named by.
    live_url = live_share_url(share_url, payload)
    store = Store(data_dir / "shotledger.db")
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    first_seen = store.report_metadata().get(ref.report_id, {}).get("first_seen_at")
    store.upsert_report(
        ref.report_id, url=live_url, fetched_at=fetched_at,
        session_date=session_date, ball_type=ref.ball_type,
        altitude=ref.altitude, temperature=ref.temperature, shot_count=len(shots))
    store.set_first_seen_at(ref.report_id, first_seen or fetched_at)
    store.mark_link_seen(ref.report_id, STATUS_ALIVE)
    store.append_shots(shots)

    mirror_path = _mirror(data_dir, ref.report_id, payload) if mirror else None
    return IngestResult(
        report_id=ref.report_id, shot_count=len(shots), session_date=session_date,
        clubs=sort_clubs({s["club"] for s in shots}), url=live_url,
        mirror_path=mirror_path)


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
    """Copy raw JSON to long-term storage. Best-effort: the scrape is already
    committed to data_dir, so an unreadable mount (full NAS, wrong permissions,
    volume forgotten in a compose file) warns rather than fails."""
    try:
        archive_dir.mkdir(parents=True, exist_ok=True)
        (archive_dir / f"{report_id}.json").write_text(raw_json)
    except OSError as exc:
        print(f"warning: could not archive report {report_id} to {archive_dir}: {exc}",
              file=sys.stderr)
