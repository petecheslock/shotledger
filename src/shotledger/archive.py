"""The share-link archive: every TrackMan link you scraped, kept readable.

TrackMan share links can stop resolving at any time, so the link itself is part
of the history — not just the shots it produced. Two artifacts, written into the
data dir so they ride along with every backup of `raw/`:

- `links.csv` — one row per report: session date, report id, the share URL,
  when we first archived it and when the live link was last confirmed alive.
  Spreadsheet-readable, git-friendly, and it survives the database.
- `links.jsonl` — same rows in JSON Lines: one JSON object per line, so two
  machines appending reports never conflict in git and `git log -p links.jsonl`
  reads as a timeline of your sessions.

The dashboard writes both after every scrape (`/links.csv`, `/links.jsonl`), and
the link-check action refreshes the liveness columns.
"""

import csv
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .scraper import report_link_alive
from .store import Store
from .urlutil import parse_share_url, ReportRef

COLUMNS = ["first_seen_at", "session_date", "report_id", "url", "fetched_at",
           "last_seen_at", "link_status", "shot_count", "ball_type", "altitude",
           "temperature", "shots_archived"]

STATUS_ALIVE = "alive"
STATUS_EXPIRED = "expired"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class LinkRecord:
    """One report in the link archive: what to open, and whether it still opens."""
    report_id: str
    url: str = ""
    session_date: str | None = None
    fetched_at: str | None = None
    first_seen_at: str | None = None
    last_seen_at: str | None = None
    link_status: str | None = None
    shot_count: int | None = None
    ball_type: str | None = None
    altitude: float | None = None
    temperature: float | None = None
    shots_archived: str | None = None

    @property
    def link(self) -> str:
        """The remote link to open, or the local copy when there is no remote one."""
        return self.url or f"/mirror/{self.report_id}"

    def as_dict(self) -> dict:
        row = {key: getattr(self, key) for key in COLUMNS if key != "shots_archived"}
        row["shots_archived"] = self.shots_archived or "no"
        return row


def archive_links(store: Store, data_dir: Path, check: bool = False,
                  only_unknown: bool = False) -> pd.DataFrame:
    """Write the link archive for every stored report and return it as a table.

    Nothing is fetched unless you pass `check=True`, so the everyday path (called
    after a scrape) is cheap and offline.

    A link that comes back **expired** never overwrites a link that was alive:
    knowing a URL used to work is worth more than knowing it doesn't now.
    """
    data_dir = Path(data_dir)
    records = build_records(store, data_dir)
    if check:
        for record in records:
            if only_unknown and record.link_status:
                continue
            check_link(record)
            store.mark_link_seen(
                record.report_id, record.link_status, seen_at=record.last_seen_at,
                mark_alive=record.link_status == STATUS_ALIVE)
    write_links_files(data_dir, records)
    rows = [r.as_dict() for r in records]
    df = pd.DataFrame(rows, columns=COLUMNS)
    if not df.empty:
        df["shots_archived"] = df["shots_archived"].astype(bool)
    return df


def build_records(store: Store, data_dir: Path) -> list[LinkRecord]:
    """Stored reports as link records, oldest first, raw JSON as the backfill."""
    metadata = store.report_metadata()
    archived = archived_json_by_report(Path(data_dir))
    records = []
    for report_id, meta in metadata.items():
        path = archived.get(report_id)
        first_seen = meta.get("first_seen_at") or _file_mtime(path)
        records.append(LinkRecord(
            report_id=report_id,
            url=meta.get("url") or "",
            session_date=meta.get("session_date"),
            fetched_at=meta.get("fetched_at"),
            first_seen_at=first_seen,
            last_seen_at=meta.get("last_seen_at"),
            link_status=meta.get("link_status"),
            shot_count=meta.get("shot_count"),
            ball_type=meta.get("ball_type"),
            altitude=meta.get("altitude"),
            temperature=meta.get("temperature"),
            shots_archived="yes" if path else None,
        ))
        if path and not meta.get("first_seen_at"):
            # Remember when we first saw this report — file mtime is the only clue
            # for history scraped before the archive kept timestamps — and never
            # revise it afterwards, so the date means "first", not "last checked".
            if first_seen:
                store.set_first_seen_at(report_id, first_seen)
    for report_id, path in sorted(archived.items()):
        if report_id in metadata:
            continue
        # Raw JSON with no database row: archived, but never parsed into shots.
        records.append(LinkRecord(report_id=report_id, shots_archived="yes",
                                  first_seen_at=_file_mtime(path)))
    records.sort(key=lambda r: (r.session_date or r.first_seen_at or "", r.report_id))
    return records


def archived_json_by_report(data_dir: Path) -> dict:
    """`{report_id: path}` for every raw JSON copy in `data_dir/raw`."""
    return {rid: paths[0] for rid, paths in raw_report_paths(Path(data_dir) / 'raw').items()}


def raw_report_paths(raw_dir: Path, strict=False) -> dict[str, list[Path]]:
    """Group legacy link-keyed files with their report, authoritative copy first."""
    found = {}
    for path in sorted(raw_dir.glob("*.json")):
        try:
            payload = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            if strict:
                raise
            payload = {}
        found.setdefault(str(payload.get("Id") or path.stem), []).append(path)
    for report_id, paths in found.items():
        paths.sort(key=lambda p: (p.stem == report_id, p.stat().st_mtime_ns, p.name), reverse=True)
    return found


def check_link(record: LinkRecord, is_alive=None, timeout: float = 30.0) -> str:
    """Try a stored link and record whether it still resolves: alive | expired.

    `is_alive(link) -> bool` is injectable for tests. A record with no URL
    (scraped from a bare report id, or JSON with no database row) has no remote
    link to re-open, so it can only come back expired.
    """
    if is_alive:
        alive = bool(is_alive(record))
    elif record.url:
        alive = report_link_alive(parse_share_url(record.url), timeout=timeout)
    else:
        alive = False
    record.last_seen_at = _now() if alive else record.last_seen_at
    if alive:
        record.link_status = STATUS_ALIVE
    elif record.link_status != STATUS_ALIVE:
        record.link_status = STATUS_EXPIRED
    return record.link_status


def write_links_files(data_dir: Path, records: list[LinkRecord]):
    """Write `links.csv` and `links.jsonl` (JSON Lines: one report per line)."""
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    rows = [r.as_dict() for r in records]
    with (data_dir / "links.csv").open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    (data_dir / "links.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows))


def merge_links_jsonl(paths) -> pd.DataFrame:
    """Read one or more `links.jsonl` files into a single table, newest last.

    For history scattered across machines: point it at several archive clones and
    it unions the reports by id, preferring rows that know more.
    """
    by_id: dict[str, dict] = {}
    for path in paths:
        for line in Path(path).read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            existing = by_id.get(row.get("report_id"))
            if existing is None or _knowledge(row) > _knowledge(existing):
                by_id[row["report_id"]] = row
    df = pd.DataFrame(list(by_id.values()), columns=COLUMNS)
    if not df.empty:
        df = df.sort_values(["first_seen_at", "report_id"]).reset_index(drop=True)
    return df


def _knowledge(row: dict) -> int:
    return sum(1 for value in row.values() if value not in (None, "", "no"))


def _file_mtime(path) -> str | None:
    if not path or not Path(path).exists():
        return None
    stamp = datetime.fromtimestamp(Path(path).stat().st_mtime, tz=timezone.utc)
    return stamp.isoformat(timespec="seconds")
