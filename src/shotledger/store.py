"""SQLite storage: a growing database of shots, appendable per report."""

import json
import math
import re
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from .parser import parse_report, SHOT_COLUMNS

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
            self._migrate(conn)

    @staticmethod
    def _migrate(conn):
        """Add columns introduced after a DB was created; drop retired ones.

        The raw JSON archives are the source of truth for shots, so a migrated
        or rebuilt database always matches the current shot schema.
        """
        shots = {row[1] for row in conn.execute("PRAGMA table_info(shots)")}
        desired = [c for c in SHOT_COLUMNS if c not in _DROPPED_COLUMNS]
        sql_types = {"club_category": "TEXT", "handedness": "TEXT"}
        for column in desired:
            if column not in shots:
                conn.execute(f"ALTER TABLE shots ADD COLUMN {column} "
                             f"{sql_types.get(column, 'REAL')}")
        for column in _DROPPED_COLUMNS:
            if column in shots:
                conn.execute(f"ALTER TABLE shots DROP COLUMN {column}")
        reports = {row[1] for row in conn.execute("PRAGMA table_info(reports)")}
        for column, sql_type in _REPORT_COLUMNS.items():
            if column not in reports:
                conn.execute(f"ALTER TABLE reports ADD COLUMN {column} {sql_type}")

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
        """Idempotent append: re-adding rows with the same ids updates in place.

        Tombstoned shots are skipped — a hidden shot stays hidden through
        re-scrapes and rebuilds alike (this is the single chokepoint every
        write path goes through).
        """
        if not rows:
            return
        with self._conn() as conn:
            hidden = {tuple(r) for r in conn.execute(
                "SELECT report_id, shot_id FROM hidden_shots")}
        rows = [row for row in rows
                if (row.get("report_id"), row.get("shot_id")) not in hidden]
        if not rows:
            return
        placeholders = ", ".join("?" * len(SHOT_COLUMNS))
        cols = ", ".join(SHOT_COLUMNS)
        update_clause = ", ".join(f"{c}=excluded.{c}" for c in SHOT_COLUMNS
                                  if c not in ("report_id", "shot_id"))
        values = [tuple(_clean(row.get(c)) for c in SHOT_COLUMNS) for row in rows]
        with self._conn() as conn:
            conn.executemany(
                f"""INSERT INTO shots ({cols}) VALUES ({placeholders})
                    ON CONFLICT(report_id, shot_id) DO UPDATE SET {update_clause}""",
                values,
            )

    def rebuild_from_raw(self, raw_dir: Path) -> int:
        """Re-derive all shots from archived raw report JSON files.

        The raw JSON has no share URL and no scrape timestamp, so whatever the
        database already knew about a report is carried over: rebuilding is how
        you recover shots, and it must never cost you the link history. Hidden
        shots stay hidden (`append_shots` skips tombstoned ids), so the count
        written is the visible one.
        """
        total = 0
        known = self.report_metadata()
        with self._conn() as conn:
            hidden = {tuple(r) for r in conn.execute(
                "SELECT report_id, shot_id FROM hidden_shots")}
        for path in sorted(Path(raw_dir).glob("*.json")):
            payload = json.loads(path.read_text())
            rows = parse_report(payload, ball_type=None, altitude=None, temperature=None)
            report_id = payload.get("Id") or path.stem
            session_dates = sorted({r["session_date"] for r in rows if r["session_date"]})
            previous = known.get(report_id, {})
            self.upsert_report(
                report_id, url=previous.get("url"), fetched_at=previous.get("fetched_at"),
                session_date=session_dates[-1] if session_dates else previous.get("session_date"),
                ball_type=previous.get("ball_type"), altitude=previous.get("altitude"),
                temperature=previous.get("temperature"),
                shot_count=len(rows) - sum(1 for r in rows if (r["report_id"], r["shot_id"]) in hidden),
            )
            self.append_shots(rows)
            total += self.visible_shot_count(report_id)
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
        from .parser import parse_report

        ids = sorted({str(s) for s in shot_ids if s})
        if not ids:
            return 0
        from .mirror import report_payload_path
        path = report_payload_path(Path(data_dir), report_id)
        if path is None:
            raise FileNotFoundError(
                f"No archived raw JSON for report {report_id}: this shot cannot "
                f"be restored (data/raw/{report_id}.json is missing).")
        payload = json.loads(path.read_text())
        meta = self.report_metadata().get(report_id, {})
        rows = [r for r in parse_report(payload, ball_type=meta.get("ball_type"),
                                        altitude=meta.get("altitude"),
                                        temperature=meta.get("temperature"))
                if r["shot_id"] in ids]
        found = {r["shot_id"] for r in rows}
        missing = [sid for sid in ids if sid not in found]
        if missing:
            raise ValueError(
                f"Shot(s) {', '.join(missing)} not found in the raw JSON for "
                f"report {report_id}.")
        with self._conn() as conn:
            conn.executemany(
                "DELETE FROM hidden_shots WHERE report_id = ? AND shot_id = ?",
                [(report_id, sid) for sid in ids])
        self.append_shots(rows)
        # separate transaction: it must run after append_shots has committed
        with self._conn() as conn:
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
