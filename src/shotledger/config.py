"""Configuration read from the environment, so a container can be pointed at
extra storage without any code or flag changes."""

import os
from urllib.parse import urlparse
from pathlib import Path

ARCHIVE_DIR_ENV = "SHOTLEDGER_ARCHIVE_DIR"
API_URL_ENV = "SHOTLEDGER_API_URL"
MIRROR_ENV = "SHOTLEDGER_MIRROR"
DEFAULT_API_URL = "https://golf-player-activities.trackmangolf.com/api/reports/getreport"


def archive_dir_from_env() -> Path | None:
    """Long-term raw-JSON archive directory, or None if archiving is off.

    Reads SHOTLEDGER_ARCHIVE_DIR. Blank/unset means off; ``~`` is expanded and
    relative paths resolve against the current directory.
    """
    return _resolve(os.environ.get(ARCHIVE_DIR_ENV))


def resolve_archive_dir(explicit: Path | str | None = None) -> Path | None:
    """An explicit path (CLI flag / test) wins over SHOTLEDGER_ARCHIVE_DIR."""
    return _resolve(explicit) if explicit else archive_dir_from_env()


def api_url_from_env() -> str:
    """TrackMan's reports API, or the override a test/mock pointed us at."""
    return os.environ.get(API_URL_ENV) or DEFAULT_API_URL


def mirrors_real_trackman(api_url: str | None = None) -> bool:
    """Whether scraping right now talks to the real TrackMan service.

    The report-page mirror copies TrackMan's own web app, so it only makes sense
    against the real thing: when `SHOTLEDGER_API_URL` points somewhere else — a
    test double, a proxy — the mirror is skipped instead of pulling the internet
    into a test or archiving someone else's app shell.
    """
    api_url = api_url or api_url_from_env()
    return urlparse(api_url).hostname == urlparse(DEFAULT_API_URL).hostname


def mirror_enabled(api_url: str | None = None) -> bool:
    """Save mirrored report pages as you scrape? `SHOTLEDGER_MIRROR=off` forces off."""
    setting = (os.environ.get(MIRROR_ENV) or "auto").strip().lower()
    if setting in ("off", "0", "false", "no"):
        return False
    if setting in ("on", "1", "true", "yes", "always"):
        return True
    return mirrors_real_trackman(api_url)


def _resolve(value: Path | str | None) -> Path | None:
    if value is None or not str(value).strip():
        return None
    return Path(value).expanduser().resolve()
