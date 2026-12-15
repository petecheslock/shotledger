"""Runtime status for the System page: identity, storage, configuration,
health. One dict in, one template out; every probe is read-only except the
explicit maintenance actions, and every path checked is shown so a wrong
mount is visible, not silently red."""

from __future__ import annotations

import os
import shutil
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

from .build_info import version_info
from .config import archive_dir_from_env

BACKUP_PREFIX = "shotledger-backup-"
BACKUP_KEEP = 5

_started_monotonic = time.monotonic()


def _human(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.0f} B"


def _dir_stat(path: Path) -> dict:
    if not path.exists():
        return {"path": str(path), "exists": False, "files": 0, "size": 0,
                "size_h": "—", "newest": None, "writable": None}
    files, total, newest = 0, 0, 0.0
    for p in path.rglob("*"):
        if p.is_file():
            files += 1
            try:
                st = p.stat()
                total += st.st_size
                newest = max(newest, st.st_mtime)
            except OSError:
                continue
    return {"path": str(path), "exists": True, "files": files, "size": total,
            "size_h": _human(total),
            "newest": (datetime.fromtimestamp(newest, timezone.utc).isoformat(timespec="seconds")
                       if newest else None),
            "writable": os.access(path, os.W_OK)}


def _db_stat(db_path: Path) -> dict:
    out = {"path": str(db_path), "exists": db_path.exists(),
           "size_h": _human(db_path.stat().st_size) if db_path.exists() else "—",
           "shots": 0, "hidden": 0, "reports": 0, "ok": False}
    if not out["exists"]:
        return out
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        for key, table in (("shots", "shots"), ("hidden", "hidden_shots"),
                           ("reports", "reports")):
            out[key] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        out["ok"] = conn.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        conn.close()
    except sqlite3.Error:
        out["ok"] = False
    return out


def _health(data_dir: Path, db: dict, raw: dict) -> list[dict]:
    """Named yes/no checks; a failing one shows the path it tried."""
    checks = []
    archived_raw = max(0, db["shots"] + db["hidden"])
    checks.append({
        "name": "Raw archive present",
        "ok": raw["exists"] and raw["files"] > 0,
        "detail": f"{raw['files']} JSON file(s) in {raw['path']}",
    })
    checks.append({
        "name": "Database integrity",
        "ok": db["ok"],
        "detail": "PRAGMA quick_check" + ("" if db["ok"] else " failed"),
    })
    archive = archive_dir_from_env()
    if archive is None:
        checks.append({"name": "Long-term archive", "ok": None,
                       "detail": "SHOTLEDGER_ARCHIVE_DIR is not set (off)"})
    else:
        ok = archive.is_dir() and os.access(archive, os.W_OK)
        checks.append({"name": "Long-term archive", "ok": ok,
                       "detail": f"{'writable' if ok else 'NOT writable'}: {archive}"})
    mirror_app = data_dir / "mirror" / "app" / "index.html"
    checks.append({
        "name": "Mirror app copy",
        "ok": mirror_app.exists(),
        "detail": (f"{mirror_app} exists" if mirror_app.exists()
                   else "not copied yet — use “Rebuild all pages” on /mirrors"),
    })
    return checks


def system_status(data_dir: Path, started_monotonic: float) -> dict:
    data_dir = Path(data_dir)
    db = _db_stat(data_dir / "shotledger.db")
    raw = _dir_stat(data_dir / "raw")
    mirror = _dir_stat(data_dir / "mirror")
    prefs = data_dir / "prefs.json"
    try:
        total, _used, free = shutil.disk_usage(data_dir)
        disk = {"free_h": _human(free), "total_h": _human(total),
                "pct": round(100 * free / total) if total else 0}
    except OSError:
        disk = {"free_h": "?", "total_h": "?", "pct": None}
    v = version_info()
    return {
        "version": v.version, "sha": v.sha, "short_sha": v.short_sha,
        "build_time": v.build_time or "unknown",
        "pid": os.getpid(),
        "uptime_s": int(time.monotonic() - started_monotonic),
        "host": os.environ.get("SHOTLEDGER_HOST") or "127.0.0.1",
        "port": os.environ.get("SHOTLEDGER_PORT") or "8321",
        "db": db, "raw": raw, "mirror": mirror,
        "prefs": {"path": str(prefs), "exists": prefs.exists()},
        "archive": (str(archive_dir_from_env()) if archive_dir_from_env() else None),
        "disk": disk,
        "health": _health(data_dir, db, raw),
        "backups": backups(data_dir),
    }


def uptime_str(seconds: int) -> str:
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    parts = ([f"{days}d"] if days else []) + ([f"{hours}h"] if hours or days else []) + \
            [f"{minutes}m"]
    return " ".join(parts)


def backups(data_dir: Path) -> list[dict]:
    out = []
    for p in sorted(Path(data_dir).glob(f"{BACKUP_PREFIX}*.db"), reverse=True):
        st = p.stat()
        out.append({"name": p.name, "size_h": _human(st.st_size),
                    "time": datetime.fromtimestamp(st.st_mtime, timezone.utc)
                            .isoformat(timespec="seconds")})
    return out


def create_backup(data_dir: Path) -> dict:
    """Online snapshot via sqlite3's backup API — safe while the app serves."""
    data_dir = Path(data_dir)
    db = data_dir / "shotledger.db"
    if not db.exists():
        raise FileNotFoundError(f"No database at {db}")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    target = data_dir / f"{BACKUP_PREFIX}{stamp}.db"
    src = dst = None
    try:
        src = sqlite3.connect(db)
        dst = sqlite3.connect(target)
        src.backup(dst)
        shots = dst.execute("SELECT COUNT(*) FROM shots").fetchone()[0]
    finally:
        for conn in (src, dst):
            if conn is not None:
                conn.close()
    pruned = []
    existing = sorted(Path(data_dir).glob(f"{BACKUP_PREFIX}*.db"), reverse=True)
    for old in existing[BACKUP_KEEP:]:
        try:
            old.unlink()
            pruned.append(old.name)
        except OSError:
            pass
    return {"name": target.name, "size_h": _human(target.stat().st_size),
            "shots": shots, "pruned": pruned, "keep": BACKUP_KEEP}
