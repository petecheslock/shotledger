"""Deterministic, privacy-conscious adapter from the private raw archive to tests.

`<repo>/raw` holds the real TrackMan report JSON — the user's actual history.
It is gitignored personal data and never committed; the tests run against it
directly instead of against a public fixture copy. (The fixture this replaces
was a copy of one real report with only its top-level ids rewritten: the shot
ids, player name and session data inside it were real, so a "sanitised"
fixture in git was never actually privacy-safe.)

What this module guarantees:

- **Read-only.** Tests never open the archive for writing. Each test copies
  the reports it asks for into its own `tmp_path` store via the `raw_store`
  fixture, so `data/shotledger.db` and `raw/` are never touched.
- **Integrity-checked.** Every byte is verified against the sha256 manifest at
  `tests/raw_archive_manifest.json` on load: a test that runs after
  the archive changed either fails loudly or refreshes the manifest on
  purpose — it can never quietly disagree with the checksums.
- **Absent archive skips.** Without the archive the raw-backed tests skip with
  an explicit reason, so a fresh public clone still runs the synthetic
  coverage. No test here ever reaches the network or an external database.

Stable handles name reports so tests never hard-code raw ids or counts. The
handles are pinned by an expected-shots oracle recomputed on every load: an
archive drift changes the count and fails the pin, it cannot silently reroute
a test to another report.
"""

import hashlib
import json
import shutil
from dataclasses import dataclass
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = REPO_ROOT / "raw"
MANIFEST_PATH = REPO_ROOT / "tests" / "raw_archive_manifest.json"

# Canonical handles: stable names for the reports the suite leans on, with the
# exact parsed-shot count they must keep (the 30 club-speed-skipped shots of
# the archive are already excluded by the parser).
_HANDLE_ORACLES = {
    "primary_report": "ac1c6c31-ba08-4a25-bcab-f33e0e9b8362",  # 2026-12-01, 4 clubs
    "activity_report": "1578cda9-e3ec-f111-972e-1cce5195beeb",  # reached via ?a=
    "largest_report": "96be44ce-58ab-f011-938d-346f2455656e",   # 70 shots
}
EXPECTED_TOTAL_SHOTS = 429

# The primary report is the single-report fixture the suite leans on; tests
# refer to it by this id exactly as they once referred to a synthetic one.
REPORT_ID = _HANDLE_ORACLES["primary_report"]
ACTIVITY_ID = _HANDLE_ORACLES["activity_report"]

REPORT_HOST = "https://web-dynamic-reports.trackmangolf.com"
# The normalisation query the app's own links carry; parse_share_url reads it
# back into ball type / altitude / temperature.
NORMALS = ("dm=c&nd=true&nd_ballType=Premium&nd_altitude=0&nd_temperature=25"
           "&nd_altitudeUnit=Meters&nd_temperatureUnit=Celsius&u=Us&v=dispersion")


def share_url(report_id: str, kind: str = "share") -> str:
    """A realistic link to a report: `?r=` for shares, `?a=` for activities."""
    param = "a" if kind == "activity" else "r"
    return f"{REPORT_HOST}/?{param}={report_id}&{NORMALS}"

SKIP_REASON = (
    f"the private raw archive is absent ({RAW_DIR}); raw-backed tests need it — "
    "run them on the machine that holds the real reports"
)


def archive_available() -> bool:
    return RAW_DIR.is_dir() and any(RAW_DIR.glob("*.json"))


def manifest_entries() -> list[dict]:
    return json.loads(MANIFEST_PATH.read_text())


def _manifest_by_file() -> dict:
    entries = {}
    for entry in manifest_entries():
        entries[entry["file"]] = entry
    return entries


def verify_integrity() -> dict:
    """Check every archive file against the checksum manifest; never write.

    Returns `{filename: payload}`. Raises AssertionError on any drift (hash,
    size, or a file present in one of the two inventories but not the other),
    so corrupted or swapped personal data can never masquerade as a fixture.
    """
    entries = _manifest_by_file()
    present = sorted(p.name for p in RAW_DIR.glob("*.json"))
    assert set(present) == set(entries), (
        "raw/ inventory differs from tests/raw_archive_manifest.json: "
        f"raw-only={sorted(set(present) - set(entries))} "
        f"manifest-only={sorted(set(entries) - set(present))}"
    )
    payloads = {}
    for name in present:
        data = (RAW_DIR / name).read_bytes()
        entry = entries[name]
        assert len(data) == entry["bytes"], (
            f"{name}: {len(data)} bytes, manifest says {entry['bytes']}")
        digest = hashlib.sha256(data).hexdigest()
        assert digest == entry["sha256"], (
            f"{name}: sha256 {digest} != manifest {entry['sha256']}")
        payloads[name] = json.loads(data)
    return payloads


@dataclass(frozen=True)
class RawArchive:
    """The checksum-verified archive, with stable handles for tests."""

    payloads: dict          # report_id -> parsed JSON payload (deep-copied per test)
    paths: dict             # report_id -> original Path (read-only; copy first)
    shot_counts: dict       # report_id -> rows parse_report() yields

    @property
    def ids(self) -> tuple:
        return tuple(sorted(self.payloads))

    @property
    def total_shots(self) -> int:
        return sum(self.shot_counts.values())

    def payload(self, handle_or_id: str) -> dict:
        """A private deep copy of one report, safe to mutate in a test."""
        return json.loads(json.dumps(self.raw(handle_or_id)))

    def raw(self, handle_or_id: str) -> dict:
        key = self.resolve(handle_or_id)
        return self.payloads[key]

    def shot_count(self, handle_or_id: str) -> int:
        return self.shot_counts[self.resolve(handle_or_id)]

    def copy_into(self, data_dir, handles=None) -> Path:
        """Copy reports into an isolated `data_dir/raw` (default: all 23).

        The archive bytes are copied verbatim — the temp store gets a faithful
        clone of `raw/` while the real archive stays untouched.
        """
        data_dir = Path(data_dir)
        raw = data_dir / "raw"
        raw.mkdir(parents=True, exist_ok=True)
        ids = ([self.resolve(h) for h in handles] if handles is not None
               else list(self.paths))
        for report_id in ids:
            shutil.copyfile(self.paths[report_id], raw / f"{report_id}.json")
        return raw

    def resolve(self, handle_or_id: str) -> str:
        return _HANDLE_ORACLES.get(handle_or_id, handle_or_id)


def load_archive() -> RawArchive:
    """Verify the archive and return it with handles pinned by their oracle."""
    from shotledger.parser import parse_report

    payloads_by_file = verify_integrity()
    payloads, paths, counts = {}, {}, {}
    for name, payload in payloads_by_file.items():
        report_id = str(payload.get("Id") or name[: -len(".json")])
        payloads[report_id] = payload
        paths[report_id] = RAW_DIR / name
        counts[report_id] = len(parse_report(payload))

    assert sum(counts.values()) == EXPECTED_TOTAL_SHOTS, (
        f"raw archive parses {sum(counts.values())} shots, "
        f"the suite oracle expects {EXPECTED_TOTAL_SHOTS}: the archive drifted "
        "and the manifest is stale — refresh it and re-check every oracle")
    for handle, report_id in _HANDLE_ORACLES.items():
        assert report_id in counts, f"{handle} ({report_id}) is not in the archive"
    assert counts[_HANDLE_ORACLES["primary_report"]] == 40
    assert counts[_HANDLE_ORACLES["activity_report"]] == 23
    assert counts[_HANDLE_ORACLES["largest_report"]] == 70
    return RawArchive(payloads=payloads, paths=paths, shot_counts=counts)


def refresh_manifest() -> list[dict]:
    """Recompute the checksum manifest from the current archive (maintenance).

    Run this deliberately when the private archive legitimately gained reports:
        python -c "import sys; sys.path.insert(0,'tests'); import raw_archive; \
print(len(raw_archive.refresh_manifest()))"
    Tests never call it — they only verify.
    """
    entries = []
    for path in sorted(RAW_DIR.glob("*.json")):
        data = path.read_bytes()
        entries.append({
            "bytes": len(data),
            "file": path.name,
            "sha256": hashlib.sha256(data).hexdigest(),
        })
    MANIFEST_PATH.write_text(json.dumps(entries, indent=2) + "\n")
    return entries


def skip_without_archive():
    return pytest.mark.skipif(not archive_available(), reason=SKIP_REASON)
