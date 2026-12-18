"""Configuration read from the environment, so a container can be pointed at
extra storage without any code or flag changes."""

import os
from urllib.parse import urlparse
from pathlib import Path

ARCHIVE_DIR_ENV = "SHOTLEDGER_ARCHIVE_DIR"
API_URL_ENV = "SHOTLEDGER_API_URL"
MIRROR_ENV = "SHOTLEDGER_MIRROR"
DEFAULT_API_URL = "https://golf-player-activities.trackmangolf.com/api/reports/getreport"
# A link to one of your own sessions (`a=<id>`) is served by the same service at a
# different path: a shared report is fetched by ReportId, a historical activity by
# ActivityId. Keep it derived so pointing SHOTLEDGER_API_URL at a test double or a
# proxy moves both endpoints together.
DEFAULT_ACTIVITY_API_URL = DEFAULT_API_URL.replace("getreport", "getactivityreport")


def api_url_for(kind: str, api_url: str | None = None) -> str:
    """The reports endpoint for a ref kind, honouring an explicit override.

    A shared report uses the configured ``api_url`` (``getreport`` by default). An
    activity is the sibling ``getactivityreport`` path — off the same host whether
    api_url is the real default or a mock, so tests that point at a double catch
    both endpoints under it.
    """
    if kind == "activity":
        base = api_url or api_url_from_env()
        return base.replace("getreport", "getactivityreport") or DEFAULT_ACTIVITY_API_URL
    return api_url or api_url_from_env()


def archive_dir_from_env() -> Path | None:
    """Long-term raw-JSON archive directory, or None if archiving is off.

    Reads SHOTLEDGER_ARCHIVE_DIR. Blank/unset means off; ``~`` is expanded and
    relative paths resolve against the current directory.
    """
    return _resolve(os.environ.get(ARCHIVE_DIR_ENV))


def resolve_archive_dir(explicit: Path | str | None = None) -> Path | None:
    """An explicit path (caller / test) wins over SHOTLEDGER_ARCHIVE_DIR."""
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
