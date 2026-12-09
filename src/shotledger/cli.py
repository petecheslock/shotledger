"""CLI: scrape TrackMan share URLs into a growing local database and analyze."""

import os
from datetime import datetime
from pathlib import Path

import click

from .charts import plot_carry_trend, plot_distances, plot_dispersion, plot_dispersion_trend
from .stats import club_history, club_stats
from .store import Store


def _default_data_dir() -> Path:
    return Path(os.environ.get("SHOTLEDGER_DATA_DIR", Path.cwd() / "data"))


def _default_output_dir() -> Path:
    return Path.cwd() / "output"


@click.group()
@click.option("--data-dir", type=click.Path(path_type=Path), default=None,
              help="Where the database and raw reports live (default ./data).")
@click.option("--output-dir", type=click.Path(path_type=Path), default=None,
              help="Where charts and CSVs are written (default ./output).")
@click.pass_context
def main(ctx, data_dir, output_dir):
    """ShotLedger: scrape TrackMan share reports into a growing shot database and analyze it."""
    ctx.obj = {
        "data_dir": data_dir or _default_data_dir(),
        "output_dir": output_dir or _default_output_dir(),
    }


@main.command()
@click.argument("share_url")
@click.option("--api-url", default=None, hidden=True)
@click.option("--archive-dir", type=click.Path(path_type=Path), default=None,
              help="Also write the raw report JSON here, for long-term storage "
                   "outside the data dir (default $SHOTLEDGER_ARCHIVE_DIR).")
@click.option("--no-mirror", is_flag=True,
              help="Skip saving the offline copy of the report page.")
@click.pass_context
def scrape(ctx, share_url, api_url, archive_dir, no_mirror):
    """Fetch a TrackMan share report and append its shots to the database."""
    from .archive import archive_links
    from .ingest import ingest, IngestError
    from .config import resolve_archive_dir
    archive = resolve_archive_dir(archive_dir)
    click.echo("Fetching report ...")
    try:
        result = ingest(share_url, data_dir=ctx.obj["data_dir"], api_url=api_url,
                        archive_dir=archive, mirror=not no_mirror)
    except IngestError as exc:
        raise click.ClickException(str(exc))
    # The link list is part of the history: keep it current after every scrape.
    archive_links(Store(ctx.obj["data_dir"] / "shotledger.db"), ctx.obj["data_dir"])
    click.echo(f"Stored {result.shot_count} shots from {result.session_date or 'unknown date'} "
               f"across {len(result.clubs)} club groups: {', '.join(result.clubs)}")
    click.echo(f"Report {result.report_id}")
    click.echo(f"Database: {ctx.obj['data_dir'] / 'shotledger.db'}")
    if result.mirror_path:
        click.echo(f"Mirrored page: {result.mirror_path}")


@main.command("list")
@click.option("--urls", "show_urls", is_flag=True,
              help="Show the share URL for each report (wrapped if long).")
@click.option("--csv", "csv_out", type=click.Path(path_type=Path), default=None,
              help="Also write the report list (with urls) here.")
@click.pass_context
def list_reports(ctx, show_urls, csv_out):
    """Show stored reports, newest session first."""
    store = Store(ctx.obj["data_dir"] / "shotledger.db")
    reports = store.list_reports()
    if reports.empty:
        click.echo("No reports stored yet. Run: shotledger scrape <share-url>")
        return
    reports = reports.sort_values("session_date", ascending=False)
    if csv_out:
        reports.to_csv(csv_out, index=False)
        click.echo(f"Wrote {csv_out}")
    if show_urls:
        for _, row in reports.iterrows():
            click.echo(f"{row['session_date'] or '?'}  {row['shot_count'] or 0:>4} shots  "
                       f"{row['report_id']}  {row['url'] or '(no url stored)'}")
        return
    click.echo(reports[["session_date", "report_id", "shot_count", "ball_type"]]
               .to_string(index=False))


@main.command("archive-links")
@click.option("--check", is_flag=True,
              help="Open every stored link and record whether it still resolves.")
@click.option("--unknown", is_flag=True,
              help="With --check, only test links never checked before.")
@click.option("--out", "out_dir", type=click.Path(path_type=Path), default=None,
              help="Where to write links.csv / links.jsonl (default: the data dir).")
@click.pass_context
def archive_links_cmd(ctx, check, unknown, out_dir):
    """Save the history of every TrackMan share URL you've scraped.

    Writes links.csv (spreadsheet) and links.jsonl (one JSON object per report, so
    archives from different machines merge cleanly) into the data dir, and prints
    the table. Runs offline unless you pass --check.
    """
    from .archive import archive_links
    data_dir = out_dir or ctx.obj["data_dir"]
    store = Store(ctx.obj["data_dir"] / "shotledger.db")
    try:
        df = archive_links(store, data_dir, check=check, only_unknown=unknown)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    if df.empty:
        click.echo("No reports stored yet. Run: shotledger scrape <share-url>")
        return
    click.echo(df[["first_seen_at", "session_date", "report_id", "link_status",
                   "shots_archived", "url"]].to_string(index=False))
    click.echo(f"\nWrote {Path(data_dir) / 'links.csv'} and links.jsonl")
    if check:
        click.echo(f"{(df['link_status'] == 'alive').sum()} alive · "
                   f"{(df['link_status'] == 'expired').sum()} expired")


@main.command()
@click.option("--serve", is_flag=True,
              help="Serve data/mirror over HTTP instead of building pages.")
@click.option("--host", default="127.0.0.1", help="With --serve: bind address.")
@click.option("--port", default=8322, type=int, help="With --serve: port.")
@click.option("--all", "rebuild_all", is_flag=True,
              help="Rewrite every page, not just the ones that are missing.")
@click.pass_context
def mirror(ctx, serve, host, port, rebuild_all):
    """Save local copies of the TrackMan report pages, readable without the links.

    Each page runs TrackMan's own report UI against the JSON in your data dir, so
    a session still opens after its share URL expires. Videos are the exception:
    TrackMan does not serve them without a login.
    """
    from .mirror import mirror_all, serve_as_file
    data_dir = ctx.obj["data_dir"]
    if serve:
        try:
            serve_as_file(data_dir / "mirror", host=host, port=port)
        except OSError as exc:
            raise click.ClickException(f"Could not serve {data_dir / 'mirror'}: {exc}")
        return
    try:
        pages = mirror_all(data_dir, only_missing=not rebuild_all)
    except RuntimeError as exc:
        raise click.ClickException(str(exc))
    if not pages:
        click.echo(f"Nothing to mirror: no unmirrored reports in {data_dir / 'raw'}.")
        return
    click.echo(f"Mirrored {len(pages)} report page(s) into {data_dir / 'mirror'}")
    click.echo(f"Open one: shotledger mirror --serve  "
               f"(or run 'shotledger serve' and visit /mirrors)")


@main.command()
@click.option("--scope", type=click.Choice(["all", "latest"]), default="all",
              help="All stored shots, or only the newest session.")
@click.option("--since", default=None, help="Restrict to shots since YYYY-MM-DD or e.g. 90d.")
@click.option("--club", default=None, help="Only this club (e.g. '7 Iron').")
@click.option("--csv-only", is_flag=True, help="Write CSVs only, skip charts.")
@click.option("--out", "out_subdir", default=None,
              help="Subfolder name inside the output dir (default: today's date).")
@click.pass_context
def analyze(ctx, scope, since, club, csv_only, out_subdir):
    """Per-club distance and dispersion stats, charts, and CSVs."""
    store = Store(ctx.obj["data_dir"] / "shotledger.db")
    if since and scope == "latest":
        raise click.ClickException("Use either --latest or --since, not both.")
    try:
        shots = store.load_shots(
            scope="since" if since else scope, since=since, club=club)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    if shots.empty:
        raise click.ClickException("No shots match that filter. Scrape a report first.")

    stats = club_stats(shots)
    scope_label = f"since {since}" if since else scope
    click.echo(f"\n{len(shots)} shots ({scope_label})\n")
    click.echo(stats.to_string(index=False))

    out_dir = _run_output_dir(ctx, out_subdir)
    shots.to_csv(out_dir / "shots.csv", index=False)
    stats.to_csv(out_dir / "club_stats.csv", index=False)
    click.echo(f"\nWrote {out_dir / 'shots.csv'} and club_stats.csv")
    if not csv_only:
        plot_distances(shots, out_dir / "distances.png")
        plot_dispersion(shots, out_dir / "dispersion.png")
        click.echo(f"Wrote {out_dir / 'distances.png'} and dispersion.png")


@main.command()
@click.option("--since", default=None, help="Restrict to shots since YYYY-MM-DD or e.g. 6m.")
@click.option("--club", default=None, help="Only this club (e.g. '7 Iron').")
@click.option("--out", "out_subdir", default=None)
@click.pass_context
def trends(ctx, since, club, out_subdir):
    """How distance and dispersion are changing across sessions."""
    store = Store(ctx.obj["data_dir"] / "shotledger.db")
    try:
        shots = store.load_shots(scope="since" if since else "all", since=since, club=club)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    if shots.empty:
        raise click.ClickException("No shots match that filter. Scrape a report first.")

    hist = club_history(shots)
    click.echo(f"\nClub history ({shots['session_date'].nunique()} sessions)\n")
    click.echo(hist.to_string(index=False))

    out_dir = _run_output_dir(ctx, out_subdir)
    hist.to_csv(out_dir / "club_history.csv", index=False)
    plot_carry_trend(shots, out_dir / "carry_trend.png")
    plot_dispersion_trend(shots, out_dir / "dispersion_trend.png")
    if shots["session_date"].nunique() < 2:
        click.echo("\nNote: trends need 2+ sessions; charts are placeholders for now.")
    click.echo(f"Wrote {out_dir / 'club_history.csv'}, carry_trend.png, "
               "dispersion_trend.png")


@main.command()
@click.pass_context
def rebuild(ctx):
    """Rebuild the database from archived raw report JSON (data/raw/*.json)."""
    data_dir: Path = ctx.obj["data_dir"]
    raw_dir = data_dir / "raw"
    if not raw_dir.exists():
        raise click.ClickException(f"No raw reports found in {raw_dir}")
    store = Store(data_dir / "shotledger.db")
    count = store.rebuild_from_raw(raw_dir)
    click.echo(f"Rebuilt database from {raw_dir}: {count} shots.")


@main.command()
@click.option("--host", default=None,
              help="Bind address. Default $SHOTLEDGER_HOST, else 127.0.0.1. "
                   "Keep it local: the app has no auth.")
@click.option("--port", default=None, type=int,
              help="Port. Default $SHOTLEDGER_PORT, else 8321.")
@click.option("--reload", is_flag=True, help="Auto-reload on code changes (dev).")
@click.pass_context
def serve(ctx, host, port, reload):
    """Run the local web dashboard (overview, trends, shots, scrape)."""
    import os
    import uvicorn
    host = host or os.environ.get("SHOTLEDGER_HOST") or "127.0.0.1"
    port = port or int(os.environ.get("SHOTLEDGER_PORT") or 8321)
    if reload:
        # uvicorn's reloader needs an import string, not an app instance
        uvicorn.run("shotledger.web_app:app", host=host, port=port, reload=True)
        return
    from .api import create_app
    click.echo(f"ShotLedger dashboard on http://{host}:{port} (data: {ctx.obj['data_dir']})")
    uvicorn.run(create_app(ctx.obj["data_dir"]), host=host, port=port, log_level="warning")


@main.command()
@click.option("--scope", type=click.Choice(["all", "latest"]), default="all")
@click.option("--since", default=None, help="Restrict to shots since YYYY-MM-DD or e.g. 90d.")
@click.option("--club", default=None, help="Only this club (e.g. '7 Iron').")
@click.pass_context
def dispersion(ctx, scope, since, club):
    """Left/right, front/back and center-of-pattern dispersion + improvement."""
    from .dispersion import (GLOSSARY, aim_window, aim_zone, dispersion_history,
                             dispersion_stats, improvement)
    store = Store(ctx.obj["data_dir"] / "shotledger.db")
    try:
        shots = store.load_shots(scope="since" if since else scope, since=since, club=club)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    if shots.empty:
        raise click.ClickException("No shots match that filter. Scrape a report first.")

    stats = dispersion_stats(shots)
    click.echo(f"\nDispersion ({len(shots)} shots)\n")
    click.echo(stats.to_string(index=False))

    win = aim_window(shots)
    cols = ["club", "shots", "side_left_yd", "side_right_yd", "width_yd",
            "carry_short_yd", "carry_long_yd", "depth_yd",
            "aim_side_yd", "aim_carry_yd"]
    click.echo("\nAim window (the yard box your club actually covers; aim at its centre)\n")
    click.echo(win[cols].to_string(index=False))
    click.echo("\nRobust box, worst shots excluded (width × depth, aim side):\n")
    click.echo(win[["club", "shots_used_robust", "robust_width_yd",
                    "robust_depth_yd", "robust_aim_side_yd"]].to_string(index=False))

    aim = aim_zone(shots)
    click.echo("\nAim zone (lay the 95% circle over the green; aim at your pattern center)\n")
    click.echo(aim[["club", "aim_side_yd", "radius_68", "radius_95",
                    "worst_case_from_aim_yd", "worst_case_from_target_yd"]].to_string(index=False))

    hist = dispersion_history(shots)
    summary = improvement(hist)
    if shots["session_date"].nunique() >= 2:
        click.echo("\nImprovement (first half vs second half of sessions)\n")
        click.echo(summary.to_string(index=False))
    else:
        click.echo("\nImprovement needs 2+ stored sessions — scrape another range report.")

    out_dir = _run_output_dir(ctx, None)
    stats.to_csv(out_dir / "dispersion_stats.csv", index=False)
    win.to_csv(out_dir / "aim_window.csv", index=False)
    aim.to_csv(out_dir / "aim_zone.csv", index=False)
    hist.to_csv(out_dir / "dispersion_history.csv", index=False)
    click.echo(f"\nWrote {out_dir / 'dispersion_stats.csv'}, aim_window.csv, aim_zone.csv "
               f"and dispersion_history.csv")

    click.echo("\nTerms:")
    for term, definition in GLOSSARY:
        click.echo(f"  {term}: {definition}")


def _run_output_dir(ctx, out_subdir):
    base: Path = ctx.obj["output_dir"]
    name = out_subdir or datetime.now().strftime("%Y-%m-%d")
    out_dir = base / name
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir
