"""End-to-end CLI tests against a live local HTTP server that mimics the
TrackMan reports API, serving the real fixture payload."""
import http.server
import threading
from types import SimpleNamespace

import pandas as pd
import pytest
from click.testing import CliRunner

from shotledger.cli import main
from conftest import FIXTURE, REPORT_ID

API_PORT = 8765
API_URL = f"http://127.0.0.1:{API_PORT}/api/reports/getreport"
SHARE_URL_LOCAL = (
    f"https://web-dynamic-reports.trackmangolf.com/?r={REPORT_ID}"
    "&nd_ballType=Premium&nd_altitude=0&nd_temperature=25"
)


class Handler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("content-length", 0))
        self.rfile.read(length)
        body = FIXTURE.read_bytes()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def api_server():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", API_PORT), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()


@pytest.fixture
def runner(tmp_path, monkeypatch, api_server):
    monkeypatch.setenv("SHOTLEDGER_API_URL", API_URL)
    monkeypatch.chdir(tmp_path)
    data_dir = tmp_path / "data"
    output_dir = tmp_path / "output"

    def invoke(*args):
        return CliRunner().invoke(
            main, ["--data-dir", str(data_dir), "--output-dir", str(output_dir), *args])

    return SimpleNamespace(invoke=invoke, data_dir=data_dir, output_dir=output_dir)


def test_dispersion_writes_aim_window_csv(runner):
    runner.invoke("scrape", SHARE_URL_LOCAL)
    result = runner.invoke("dispersion")
    assert result.exit_code == 0, result.output
    import csv
    matches = list(runner.output_dir.glob("*/aim_window.csv"))
    assert matches, f"aim_window.csv not found under {runner.output_dir}"
    with open(matches[0]) as fh:
        row = next(csv.DictReader(fh))
    assert {"club", "side_left_yd", "side_right_yd", "width_yd",
            "carry_short_yd", "carry_long_yd", "depth_yd",
            "aim_side_yd", "aim_carry_yd"} <= set(row)


def test_dispersion_prints_window_before_aim_zone(runner):
    """The window is the simple headline; the sigma model follows it."""
    runner.invoke("scrape", SHARE_URL_LOCAL)
    out = runner.invoke("dispersion").output
    assert "Aim window" in out and "Aim zone" in out
    assert out.index("Aim window") < out.index("Aim zone")


def test_scrape_with_archive_dir_writes_raw_copy(runner, tmp_path):
    archive = tmp_path / "vault"
    result = runner.invoke("scrape", "--archive-dir", str(archive), SHARE_URL_LOCAL)
    assert result.exit_code == 0, result.output
    assert (archive / f"{REPORT_ID}.json").exists()
    assert (runner.data_dir / "raw" / f"{REPORT_ID}.json").exists()


def test_scrape_archives_from_env_var(runner, tmp_path, monkeypatch):
    archive = tmp_path / "env-vault"
    monkeypatch.setenv("SHOTLEDGER_ARCHIVE_DIR", str(archive))
    result = runner.invoke("scrape", SHARE_URL_LOCAL)
    assert result.exit_code == 0, result.output
    assert (archive / f"{REPORT_ID}.json").exists()


def test_scrape_with_no_archive_configured_writes_only_the_data_dir(runner, monkeypatch):
    """A scrape writes into the data dir and nowhere else.

    The data dir holds the whole history: the db, the raw JSON, the link archive,
    and the mirrored pages. `--archive-dir` is the only way anything escapes it.
    """
    monkeypatch.delenv("SHOTLEDGER_ARCHIVE_DIR", raising=False)
    result = runner.invoke("scrape", SHARE_URL_LOCAL)
    assert result.exit_code == 0, result.output
    assert sorted(p.name for p in runner.data_dir.iterdir()) == [
        "links.csv", "links.jsonl", "mirror", "raw", "shotledger.db"]


def test_scrape_then_list_and_analyze_end_to_end(runner):
    result = runner.invoke("scrape", SHARE_URL_LOCAL)
    assert result.exit_code == 0, result.output
    assert REPORT_ID in result.output
    assert (runner.data_dir / "raw" / f"{REPORT_ID}.json").exists()

    result = runner.invoke("list")
    assert result.exit_code == 0
    assert REPORT_ID in result.output
    assert "40" in result.output  # shot count shown

    result = runner.invoke("analyze")
    assert result.exit_code == 0, result.output
    # per-club rows shown with distance stats
    for club in ("7 Iron", "8 Iron", "Pitching Wedge", "50 Wedge"):
        assert club in result.output
    names = {p.name for p in runner.output_dir.rglob("*")}
    assert "distances.png" in names
    assert "dispersion.png" in names
    assert "shots.csv" in names
    assert "club_stats.csv" in names


def test_scrape_twice_is_idempotent(runner):
    runner.invoke("scrape", SHARE_URL_LOCAL)
    runner.invoke("scrape", SHARE_URL_LOCAL)
    result = runner.invoke("analyze", "--csv-only")
    assert result.exit_code == 0, result.output
    csvs = sorted(runner.output_dir.rglob("shots.csv"))
    df = pd.read_csv(csvs[-1])
    assert len(df) == 40


def test_scrape_bad_url_fails_cleanly(runner):
    result = runner.invoke("scrape", "https://example.com/nope")
    assert result.exit_code != 0
    assert "report id" in result.output.lower()


def test_analyze_latest_scope(runner):
    runner.invoke("scrape", SHARE_URL_LOCAL)
    result = runner.invoke("analyze", "--scope", "latest", "--csv-only")
    assert result.exit_code == 0, result.output
    csvs = sorted(runner.output_dir.rglob("shots.csv"))
    df = pd.read_csv(csvs[-1])
    assert len(df) == 40


def test_analyze_since_and_club_filters(runner):
    runner.invoke("scrape", SHARE_URL_LOCAL)
    result = runner.invoke("analyze", "--club", "7 Iron", "--csv-only")
    assert result.exit_code == 0, result.output
    csvs = sorted(runner.output_dir.rglob("shots.csv"))
    df = pd.read_csv(csvs[-1])
    assert len(df) == 10
    assert set(df["club"]) == {"7 Iron"}

    result = runner.invoke("analyze", "--since", "2020-01-01", "--csv-only")
    assert result.exit_code == 0, result.output

    result = runner.invoke("analyze", "--since", "2030-01-01")
    assert result.exit_code != 0  # nothing that recent


def test_trends_end_to_end(runner):
    runner.invoke("scrape", SHARE_URL_LOCAL)
    result = runner.invoke("trends")
    assert result.exit_code == 0, result.output
    names = {p.name for p in runner.output_dir.rglob("*.png")}
    assert "carry_trend.png" in names
    assert "dispersion_trend.png" in names


def test_rebuild_from_raw(runner):
    runner.invoke("scrape", SHARE_URL_LOCAL)
    (runner.data_dir / "shotledger.db").unlink()
    result = runner.invoke("rebuild")
    assert result.exit_code == 0, result.output
    result = runner.invoke("analyze", "--csv-only")
    assert result.exit_code == 0, result.output
    csvs = sorted(runner.output_dir.rglob("shots.csv"))
    df = pd.read_csv(csvs[-1])
    assert len(df) == 40


def test_serve_command_exists():
    result = CliRunner().invoke(main, ["serve", "--help"])
    assert result.exit_code == 0
    assert "--port" in result.output
