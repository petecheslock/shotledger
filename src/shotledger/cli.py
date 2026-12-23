"""CLI: launch the ShotLedger web app.

The app is the interface — scraping, analysis, and shot management all live in
the web API. This command only starts it.
"""

import os
from pathlib import Path

import click


def _default_data_dir() -> Path:
    return Path(os.environ.get("SHOTLEDGER_DATA_DIR", Path.cwd() / "data"))


@click.group()
@click.option("--data-dir", type=click.Path(path_type=Path), default=None,
              help="Where the database and raw reports live (default $SHOTLEDGER_DATA_DIR, else ./data).")
@click.pass_context
def main(ctx, data_dir):
    """ShotLedger: a local golf shot database with a web dashboard. Run `serve`."""
    ctx.obj = {"data_dir": data_dir or _default_data_dir()}


@main.command()
@click.option("--host", default=None,
              help="Bind address. Default $SHOTLEDGER_HOST, else 127.0.0.1. "
                   "Keep it local: the app has no auth.")
@click.option("--port", default=None, type=int,
              help="Port. Default $SHOTLEDGER_PORT, else 8321.")
@click.option("--reload", is_flag=True, help="Auto-reload on code changes (dev).")
@click.pass_context
def serve(ctx, host, port, reload):
    """Run the local web dashboard (overview, shots, dispersion, impact, gapping, scrape)."""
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
