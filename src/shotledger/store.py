"""SQLite storage: a growing database of shots, appendable per report."""

import json
import math
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from .parser import parse_report, parse_snapshot, SHOT_COLUMNS
from .units import finite_number
from .urlutil import live_share_url

_SCHEMA = """
CREATE TABLE IF NOT EXISTS reports (
    report_id TEXT PRIMARY KEY,
    url TEXT,
    fetched_at TEXT,
    session_date TEXT,
    ball_type TEXT,
    altitude REAL,
    temperature REAL,
    shot_count INTEGER,
    -- link history: kept even when the share link itself stops resolving
    first_seen_at TEXT,
    last_seen_at TEXT,
    link_status TEXT
);
CREATE TABLE IF NOT EXISTS shots (
    report_id TEXT NOT NULL,
    shot_id TEXT NOT NULL,
    session_date TEXT,
    shot_time TEXT,
    club TEXT,
    ball_type TEXT,
    carry_yd REAL, total_yd REAL, carry_side_yd REAL, total_side_yd REAL,
    club_speed_mph REAL, ball_speed_mph REAL, spin_rate_rpm REAL,
    launch_angle REAL, dynamic_loft REAL, face_angle REAL, club_path REAL,
    face_to_path REAL, attack_angle REAL, smash_factor REAL, hang_time_s REAL,
    impact_height REAL, impact_offset REAL,
    launch_direction REAL, curve REAL, spin_axis REAL, spin_loft REAL,
    max_height_yd REAL, landing_angle REAL, low_point_yd REAL,
    spin_index REAL, smash_index REAL, ball_speed_diff_mph REAL,
    spin_rate_diff REAL, club_category TEXT, handedness TEXT,
    tee_position_x REAL, tee_position_y REAL, tee_position_z REAL,
    PRIMARY KEY (report_id, shot_id)
);
CREATE INDEX IF NOT EXISTS idx_shots_date ON shots (session_date);
CREATE INDEX IF NOT EXISTS idx_shots_club ON shots (club);
-- Tombstones for shots hidden in the web app. The row leaves `shots` (so no read
-- path can leak a hidden shot into an aggregate) and the raw JSON stays intact:
-- a hidden shot is reconstructable, and every write path skips tombstoned ids,
-- so re-scraping or rebuilding never resurrects it.
CREATE TABLE IF NOT EXISTS hidden_shots (
    report_id TEXT NOT NULL,
    shot_id   TEXT NOT NULL,
    hidden_at TEXT NOT NULL,
    PRIMARY KEY (report_id, shot_id)
);
"""

# Columns dropped from the shots table (kept here so old databases migrate away
# from them; raw JSON archives still contain everything).
_DROPPED_COLUMNS = {"facility"}

# Added after the first release: the link archive (when we first saw a report,
# when its share URL last resolved, and whether it still does).
_REPORT_COLUMNS = {"first_seen_at": "TEXT", "last_seen_at": "TEXT", "link_status": "TEXT"}


def _clean(value):
    """Null out NaN before it reaches SQLite, which would store it as 0.0.

    A club speed of "nan" arrives as a NaN float; it must become NULL, not a
    fake zero that pollutes every average. Text columns deliberately store ""
    (e.g. shot_time), so only NaN is touched here.
    """
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


class Store:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as conn:
            conn.executescript(_SCHEMA)
            if self._schema_changes(conn):
                conn.execute("BEGIN IMMEDIATE")
                # Another opener may have migrated while we waited for the lock.
                for statement in self._schema_changes(conn):
                    conn.execute(statement)

    @staticmethod
    def _schema_changes(conn):
        """Find columns introduced after a DB was created or since retired.

        The raw JSON archives are the source of truth for shots, so a migrated
        or rebuilt database always matches the current shot schema.
        """
        changes = []
        shots = {row[1] for row in conn.execute("PRAGMA table_info(shots)")}
        desired = [c for c in SHOT_COLUMNS if c not in _DROPPED_COLUMNS]
        sql_types = {"club_category": "TEXT", "handedness": "TEXT"}
        for column in desired:
            if column not in shots:
                changes.append(f"ALTER TABLE shots ADD COLUMN {column} "
                               f"{sql_types.get(column, 'REAL')}")
        for column in _DROPPED_COLUMNS:
            if column in shots:
                changes.append(f"ALTER TABLE shots DROP COLUMN {column}")
        reports = {row[1] for row in conn.execute("PRAGMA table_info(reports)")}
        for column, sql_type in _REPORT_COLUMNS.items():
            if column not in reports:
                changes.append(f"ALTER TABLE reports ADD COLUMN {column} {sql_type}")
        return changes

    def _conn(self):
        return sqlite3.connect(self.db_path)

    # -- writes ---------------------------------------------------------

    def upsert_report(self, report_id, url=None, fetched_at=None, session_date=None,
                      ball_type=None, altitude=None, temperature=None, shot_count=0):
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO reports (report_id, url, fetched_at, session_date,
                       ball_type, altitude, temperature, shot_count)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(report_id) DO UPDATE SET
                       url=excluded.url, fetched_at=excluded.fetched_at,
                       session_date=excluded.session_date, ball_type=excluded.ball_type,
                       altitude=excluded.altitude, temperature=excluded.temperature,
                       shot_count=excluded.shot_count""",
                (report_id, url, fetched_at, session_date, ball_type,
                 altitude, temperature, shot_count),
            )

    def append_shots(self, rows):
        """Append individual rows, checking tombstones in the write transaction."""
        if not rows:
            return
        rows = list(rows)
        with self._conn() as conn:
            self._write_rows(conn, rows)
            for rid in {row['report_id'] for row in rows}:
                self._refresh_shot_count(conn, rid)

    @staticmethod
    def _write_rows(conn, rows):
        # Enforce the import contract at the storage chokepoint as well as in
        # the parser. This covers direct append callers and every snapshot path.
        rows = [row for row in rows
                if finite_number(row.get("club_speed_mph")) is not None]
        if not rows:
            return
        placeholders = ", ".join("?" * len(SHOT_COLUMNS))
        cols = ", ".join(SHOT_COLUMNS)
        update_clause = ", ".join(f"{c}=excluded.{c}" for c in SHOT_COLUMNS
                                  if c not in ("report_id", "shot_id"))
        values = [tuple(_clean(row.get(c)) for c in SHOT_COLUMNS) +
                  (row['report_id'], row['shot_id']) for row in rows]
        conn.executemany(
            f"""INSERT INTO shots ({cols}) SELECT {placeholders} WHERE NOT EXISTS
                (SELECT 1 FROM hidden_shots WHERE report_id = ? AND shot_id = ?)
                ON CONFLICT(report_id, shot_id) DO UPDATE SET {update_clause}""", values)

    def _replace_rows(self, conn, report_id, rows, blank_ids):
        # Move any identifiable local hide before writing the current visible
        # rows. If both keys already have a tombstone, keep the canonical one.
        conn.executemany("UPDATE OR IGNORE hidden_shots SET report_id=? "
                         "WHERE report_id='' AND shot_id=?",
                         ((report_id, sid) for sid in blank_ids))
        for table in ('shots', 'hidden_shots'):
            conn.executemany(f"DELETE FROM {table} WHERE report_id='' AND shot_id=?",
                             ((sid,) for sid in blank_ids))
        conn.execute("DELETE FROM shots WHERE report_id = ?", (report_id,))
        self._write_rows(conn, (dict(row, report_id=report_id) for row in rows))
        return self._refresh_shot_count(conn, report_id)

    @staticmethod
    def _legacy_blank_ids(conn, archives, incoming_id=None, incoming=None):
        """Attribute blank-key rows using old and incoming no-Id snapshots."""
        orphan_ids = {row[0] for row in conn.execute(
            "SELECT shot_id FROM shots WHERE report_id='' UNION "
            "SELECT shot_id FROM hidden_shots WHERE report_id='' ")}
        if not orphan_ids:
            return {}

        owners = {}

        def record(report_id, payload):
            if payload.get('Id'):
                return
            ids = {str(s['Id']) for group in payload.get('StrokeGroups') or []
                   if isinstance(group, dict) for s in group.get('Strokes') or []
                   if isinstance(s, dict) and s.get('Id')}
            ids.update(str(sid) for sid in (payload.get('Settings') or {}).get('HiddenShots') or [])
            for sid in orphan_ids & ids:
                owners.setdefault(sid, set()).add(report_id)

        # A payload without Id is indexed under its filename; mismatching
        # aliases cannot have created blank-key shots. Read the old copy while
        # still holding the lock, before ingest publishes its replacement.
        for report_id, paths in archives.items():
            for path in paths:
                if path.stem == report_id:
                    try:
                        payload = json.loads(path.read_text())
                    except (OSError, json.JSONDecodeError):
                        continue
                    record(report_id, payload)
        if incoming is not None:
            record(incoming_id, incoming)

        by_report = {}
        for sid, report_ids in owners.items():
            if len(report_ids) == 1:
                report_id, = report_ids
                by_report.setdefault(report_id, []).append(sid)
        return by_report

    def _merge_archived_aliases(self, conn, archives, report_id):
        for path in archives.get(report_id, []):
            if path.stem not in archives:
                self._merge_old_report(conn, path.stem, report_id)

    @staticmethod
    def _merge_old_report(conn, alias, report_id):
        """Repair old imports whose URL/metadata and shots had different keys."""
        if alias == report_id:
            return
        alias_meta = conn.execute("SELECT * FROM reports WHERE report_id = ?", (alias,)).fetchone()
        if alias_meta:
            # Older versions rewrote the id in the fetched URL. Its original id
            # survives in the filename and the old metadata key.
            url = live_share_url(alias_meta['url'] or '', {'Id': alias})
            conn.execute("""UPDATE reports SET url = coalesce(url, ?),
                fetched_at = coalesce(fetched_at, ?), ball_type = coalesce(ball_type, ?),
                altitude = coalesce(altitude, ?), temperature = coalesce(temperature, ?),
                first_seen_at = coalesce(min(first_seen_at, ?), first_seen_at, ?),
                last_seen_at = coalesce(max(last_seen_at, ?), last_seen_at, ?),
                link_status = coalesce(link_status, ?) WHERE report_id = ?""",
                (url, alias_meta['fetched_at'], alias_meta['ball_type'], alias_meta['altitude'],
                 alias_meta['temperature'], alias_meta['first_seen_at'], alias_meta['first_seen_at'],
                 alias_meta['last_seen_at'], alias_meta['last_seen_at'], alias_meta['link_status'],
                 report_id))
        conn.execute("INSERT OR IGNORE INTO hidden_shots SELECT ?, shot_id, hidden_at "
                     "FROM hidden_shots WHERE report_id = ?", (report_id, alias))
        for table in ('hidden_shots', 'shots', 'reports'):
            conn.execute(f"DELETE FROM {table} WHERE report_id = ?", (alias,))

    @contextmanager
    def ingest_snapshot(self, report_id, ref, rows, payload, url, fetched_at, session_date):
        """Hold the SQLite writer lock through publication of the raw archive."""
        from .archive import raw_report_paths
        with self._conn() as conn:
            conn.row_factory = sqlite3.Row
            # Acquire the commit lock before publishing a file: a reader in
            # rollback-journal mode can otherwise block the eventual COMMIT
            # after the new JSON has already replaced the previous snapshot.
            conn.execute("BEGIN EXCLUSIVE")
            conn.execute("INSERT OR IGNORE INTO reports (report_id) VALUES (?)", (report_id,))
            archives = raw_report_paths(self.db_path.parent / 'raw')
            self._merge_archived_aliases(conn, archives, report_id)
            blank_ids = self._legacy_blank_ids(conn, archives, report_id, payload)
            conn.execute("""UPDATE reports SET url=?, fetched_at=?, session_date=?,
                ball_type=?, altitude=?, temperature=?, first_seen_at=coalesce(first_seen_at, ?),
                last_seen_at=?, link_status='alive' WHERE report_id=?""",
                (url, fetched_at, session_date, ref.ball_type, ref.altitude, ref.temperature,
                 fetched_at, fetched_at, report_id))
            count = self._replace_rows(conn, report_id, rows, blank_ids.get(report_id, []))
            clubs = [row[0] for row in conn.execute(
                "SELECT DISTINCT club FROM shots WHERE report_id=?", (report_id,))]
            yield count, clubs

    def rebuild_from_raw(self, raw_dir: Path) -> int:
        """Re-derive all shots from archived raw report JSON files.

        The raw JSON has no share URL and no scrape timestamp, so whatever the
        database already knew about a report is carried over: rebuilding is how
        you recover shots, and it must never cost you the link history. Hidden
        shots stay hidden (every insert checks tombstones), so the count
        written is the visible one.
        """
        from .archive import raw_report_paths
        with self._conn() as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN IMMEDIATE")
            total = 0
            archives = raw_report_paths(Path(raw_dir), strict=True)
            blank_ids = self._legacy_blank_ids(conn, archives)
            for report_id, paths in archives.items():
                conn.execute("INSERT OR IGNORE INTO reports (report_id) VALUES (?)", (report_id,))
                self._merge_archived_aliases(conn, archives, report_id)
                payload = json.loads(paths[0].read_text())
                meta = conn.execute("SELECT * FROM reports WHERE report_id=?", (report_id,)).fetchone()
                rows = parse_snapshot(payload, ball_type=meta['ball_type'], altitude=meta['altitude'],
                                      temperature=meta['temperature'])
                session_date = snapshot_date(rows, payload) or meta['session_date']
                conn.execute("UPDATE reports SET session_date=? WHERE report_id=?", (session_date, report_id))
                total += self._replace_rows(conn, report_id, rows, blank_ids.get(report_id, []))
            return total

    # -- hide / unhide ----------------------------------------------------

    def hide_shots(self, report_id, shot_ids) -> int:
        """Delete shots from the table and tombstone them, atomically.

        Idempotent: re-hiding a hidden shot changes nothing. Ids not in this
        report (or already hidden) are tolerated; hiding is defined by the
        tombstone, not by a row having been present.
        """
        ids = sorted({str(s) for s in shot_ids if s})
        if not ids:
            return 0
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._conn() as conn:
            conn.executemany(
                "INSERT OR IGNORE INTO hidden_shots (report_id, shot_id, hidden_at) "
                "VALUES (?, ?, ?)",
                [(report_id, sid, now) for sid in ids])
            conn.executemany(
                "DELETE FROM shots WHERE report_id = ? AND shot_id = ?",
                [(report_id, sid) for sid in ids])
            self._refresh_shot_count(conn, report_id)
        return len(ids)

    def unhide_shots(self, report_id, shot_ids, data_dir) -> int:
        """Restore hidden shots from the archived raw JSON, atomically.

        The raw JSON is the source of truth: the restored rows are re-parsed
        exactly as ingest would have written them, with the report's stored
        ball/altitude/temperature metadata. Tombstones for the named ids are
        removed first so the append chokepoint lets them through.
        """
        ids = sorted({str(s) for s in shot_ids if s})
        if not ids:
            return 0
        from .mirror import report_payload_path
        with self._conn() as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN IMMEDIATE")
            path = report_payload_path(Path(data_dir), report_id)
            if path is None:
                raise FileNotFoundError(f"No archived raw JSON for report {report_id}: "
                                        "this shot cannot be restored.")
            payload = json.loads(path.read_text())
            meta = conn.execute("SELECT ball_type, altitude, temperature FROM reports "
                                "WHERE report_id=?", (report_id,)).fetchone()
            parsed = parse_report(payload, **dict(meta or {}))
            rows = [dict(r, report_id=report_id) for r in parsed if r['shot_id'] in ids]
            missing = sorted(set(ids) - {r['shot_id'] for r in rows})
            if missing:
                raise ValueError(f"Shot(s) {', '.join(missing)} not found in the raw JSON "
                                 f"for report {report_id}.")
            conn.executemany(
                "DELETE FROM hidden_shots WHERE report_id = ? AND shot_id = ?",
                [(report_id, sid) for sid in ids])
            self._write_rows(conn, rows)
            self._refresh_shot_count(conn, report_id)
        return len(rows)

    def hidden_shots(self, report_id) -> pd.DataFrame:
        """Tombstones for one report (report_id, shot_id, hidden_at)."""
        with self._conn() as conn:
            return pd.read_sql_query(
                "SELECT * FROM hidden_shots WHERE report_id = ? ORDER BY hidden_at",
                conn, params=[report_id])

    def visible_shot_count(self, report_id) -> int:
        with self._conn() as conn:
            return conn.execute(
                "SELECT COUNT(*) FROM shots WHERE report_id = ?",
                (report_id,)).fetchone()[0]

    def _refresh_shot_count(self, conn, report_id):
        """Keep reports.shot_count equal to the visible shots after hide/unhide."""
        count = conn.execute("SELECT COUNT(*) FROM shots WHERE report_id = ?",
                             (report_id,)).fetchone()[0]
        conn.execute("UPDATE reports SET shot_count = ? WHERE report_id = ?",
                     (count, report_id))
        return count

    # -- reads ----------------------------------------------------------

    def list_reports(self) -> pd.DataFrame:
        with self._conn() as conn:
            return pd.read_sql_query(
                "SELECT * FROM reports ORDER BY session_date, report_id", conn)

    def report_metadata(self) -> dict:
        """Stored metadata per report id (what the link archive is made of)."""
        columns = ["report_id", "url", "fetched_at", "session_date", "ball_type",
                   "altitude", "temperature", "shot_count", "first_seen_at",
                   "last_seen_at", "link_status"]
        with self._conn() as conn:
            rows = conn.execute(
                f"SELECT {', '.join(columns)} FROM reports").fetchall()
        return {row[0]: dict(zip(columns, row)) for row in rows}

    def mark_link_seen(self, report_id: str, status: str, seen_at: str | None = None,
                       mark_alive: bool = True):
        """Record that a stored share link was checked (still alive or expired)."""
        if mark_alive:
            seen_at = seen_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._conn() as conn:
            conn.execute(
                """UPDATE reports SET last_seen_at = ?, link_status = ?
                   WHERE report_id = ?""",
                (seen_at, status, report_id))

    def set_first_seen_at(self, report_id: str, first_seen_at: str):
        with self._conn() as conn:
            conn.execute("UPDATE reports SET first_seen_at = ? WHERE report_id = ?",
                         (first_seen_at, report_id))

    def shot_row(self, report_id, shot_id) -> dict | None:
        """One visible shot's full row, or None if absent/hidden."""
        with self._conn() as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT * FROM shots WHERE report_id = ? AND shot_id = ?",
                               (str(report_id), str(shot_id))).fetchone()
        return dict(row) if row else None

    def load_shots(self, scope: str = "all", since: str | None = None,
                   date_from: str | None = None, date_to: str | None = None,
                   club: str | None = None) -> pd.DataFrame:
        """Load shots filtered by scope and inclusive date bounds.

        Explicit ``date_from``/``date_to`` values select a bounded range rather
        than a session scope. Combining them with ``scope=latest`` is rejected so
        the two meanings cannot be confused. The legacy ``since`` argument is also
        a lower bound: it selects a bounded range and must agree with an explicit
        ``date_from`` when both are supplied. Relative windows such as ``30d`` are
        accepted only for ``since``; explicit ``from`` and ``to`` values must be ISO
        dates.
        """
        if scope == "latest" and (date_from or date_to or since):
            raise ValueError(
                "scope=latest cannot be combined with date bounds; "
                "use scope=all with from/to/since")

        lower = date_from or since
        if date_from and since:
            parsed_from = _valid_date(date_from, "from")
            parsed_since = _parse_since(since, arg_name="since")
            if parsed_from != parsed_since:
                raise ValueError(
                    "since and from must match when both are supplied; "
                    "use from/to for an explicit range")
            lower = parsed_from
        elif since:
            lower = _parse_since(since, arg_name="since")
        elif date_from:
            lower = _valid_date(date_from, "from")

        upper = _valid_date(date_to, "to") if date_to else None
        if lower and upper and lower > upper:
            raise ValueError("date range is reversed: lower bound must be on or before upper bound")

        if scope not in ("all", "latest", "since", None):
            raise ValueError(f"Unknown scope {scope!r} (use all|latest|since)")

        clauses, params = [], []
        if lower:
            clauses.append("session_date >= ?")
            params.append(lower)
        if upper:
            clauses.append("session_date <= ?")
            params.append(upper)
        if not lower and not upper:
            if scope == "latest":
                clauses.append("session_date = (SELECT MAX(session_date) FROM shots)")
            elif scope == "since":
                # Preserve the internal legacy scope for direct store callers,
                # but fail clearly when its required lower bound is missing.
                if not since:
                    raise ValueError("scope=since requires a since date or window")
                clauses.append("session_date >= ?")
                params.append(_parse_since(since, arg_name="since"))
        if club:
            clauses.append("club = ?")
            params.append(club)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._conn() as conn:
            df = pd.read_sql_query(
                f"SELECT * FROM shots {where} ORDER BY session_date, shot_time",
                conn, params=params)
        return df


_SINCE_RE = re.compile(r"^(\d+)\s*(d|w|m|y)$", re.I)


def snapshot_date(rows, payload):
    dates = [r['session_date'] for r in rows if r['session_date']]
    if not dates:
        dates = [str(g['Date'])[:10] for g in payload.get('StrokeGroups') or []
                 if isinstance(g, dict) and g.get('Date')]
    return max(dates, default='')


def _valid_date(value: str, name: str) -> str:
    """Validate an ISO date coming from a query parameter (never interpolated raw)."""
    if not isinstance(value, str):
        raise ValueError(f"Invalid {name!r} date {value!r}: use YYYY-MM-DD")
    try:
        return date.fromisoformat(value.strip()).isoformat()
    except (TypeError, ValueError):
        raise ValueError(f"Invalid {name!r} date {value!r}: use YYYY-MM-DD")


def _parse_since(since: str | None, arg_name: str = "since") -> str:
    """Accept an ISO date or a relative window such as ``90d``, ``6m``, ``2y``."""
    if not since:
        raise ValueError(
            f"{arg_name} requires a date (YYYY-MM-DD) or window like 90d/6m/2y")
    if not isinstance(since, str):
        raise ValueError(f"Invalid {arg_name} {since!r}: use YYYY-MM-DD or e.g. 90d")
    since = since.strip()
    match = _SINCE_RE.match(since)
    if match:
        n, unit = int(match.group(1)), match.group(2).lower()
        days = {"d": 1, "w": 7, "m": 30, "y": 365}[unit] * n
        # Resolve relative windows in UTC so results do not depend on the host's
        # local timezone or the time of day.
        return (datetime.now(timezone.utc).date() - timedelta(days=days)).isoformat()
    try:
        return date.fromisoformat(since).isoformat()
    except ValueError:
        raise ValueError(
            f"Invalid {arg_name} {since!r}: use YYYY-MM-DD or e.g. 90d")
