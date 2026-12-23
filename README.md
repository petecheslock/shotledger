# ShotLedger

Personal golf shot database: scrape TrackMan report URLs into a growing local SQLite
database of your shots, with a web dashboard for distance / dispersion stats,
charts, CSVs, and shot cleanup — including trends across all your range sessions.

Two kinds of `web-dynamic-reports.trackmangolf.com` link work:

- **Shared reports** — `/?r=<id>` — a report someone shared with you (or you emailed).
- **Your own activities** — `/?a=<id>` — a historical session you reach from your
  TrackMan history. These are *not* shared links; the page still renders them, so
  you can scrape your past sessions even when they were never shared.

No login and no browser scraping: the report page is a React app that pulls full shot
JSON from `golf-player-activities.trackmangolf.com` — `api/reports/getreport` for a
shared report (`ReportId`), or `api/reports/getactivityreport` for one of your own
activities (`ActivityId`) — and this tool calls that API directly with the id from your
link. Neither endpoint needs authentication.

## Setup

```bash
git clone https://github.com/petecheslock/shotledger.git && cd shotledger
uv sync
uv run pytest        # no network needed; full coverage needs your raw/ archive
```

Requires [uv](https://docs.astral.sh/uv/). Python 3.12 comes from `uv.lock`; you do
not need to install it separately.

## Usage

### Web dashboard (everything from the browser)

```bash
uv run shotledger serve        # → http://127.0.0.1:8321
```

- **Overview** — club stats (longest/middle/shortest, left/right bias, dispersion),
  per-club carry lanes with every finite shot, Typical carry and p20–p80 bands
  when supported by the sample, plus a TrackMan-style dispersion map: shots on a 25-yd sample fairway
  with centerline, per club or all clubs with 1σ/2σ per-axis spread ellipses and gapping
  bands; scope switch: all / latest sessions, or any start → finish date range
  with one-click last 1/3/6/12-month presets
- **Trends** — pooled shot-level rolling spread on a calendar-date axis, with
  warm-up/missing-value gaps and breaks after absences over 30 days. Explicit,
  disjoint date ranges can be compared per club using the same carry, side,
  raw/robust σ and rolling metrics (rolling spread in both yards and % of carry), with shot counts, finite metric counts and distinct
  practice dates on both sides. Changes are observations, not improvement or
  confidence verdicts.
- **Dispersion** — your **aim window** per club (the yard box you actually cover,
  bounded by your measured left/right/short/long extremes), the 1σ/2σ ellipses
  overlaid on the landing pattern, and raw-vs-robust static spread summaries.
  Time-series readings live on Trends.
- **Impact** — raw club-face impact dots for one club, with exact filtered,
  usable and excluded-impact counts, strike summaries and a semantic shot list.
  TrackMan metres are converted to millimetres; positive offset is toe, negative
  heel, positive height is high and negative low. A neutral 10 mm coordinate grid
  keeps heel left/toe right and high at the top without inventing a club-head
  outline. Select a dot for shot details. Density/heatmap rendering is not
  released until browser and accessibility checks can be completed.
- **Gapping** — one question: *what does good contact normally produce with
  each club?* One lane per club, longest to shortest, showing the centre-strike
  median carry, the middle of the results (p20–p80), a faint all-shot median
  reference, and the signed gap to the adjacent club above. A simple
  All shots / Centre strikes toggle switches the data; centre strike is impact
  within 16 mm of face centre. A club selector narrows the view to one lane
  (default: all clubs); clicking a lane opens its shots in the shot panel.
- **Shots** — filterable, sortable shot table + CSV export
- **Links** — every share URL you've scraped, when you first got it, whether it still
  opens, and what's archived locally; **Check links** re-opens them all, and the table
  downloads as `links.csv` or `links.jsonl`
- **Mirrors** — report pages that open in TrackMan's own UI from your archived JSON,
  after the share link stops working
- **Scrape** — paste one or many TrackMan share URLs and hit Scrape; results appear
  per URL with a link into the fresh session. Re-pasting an old URL is safe (idempotent).

The app is **API-first**: the web app (and its JSON API under `/api/`) is the whole
interface — `shotledger` itself only starts it. `GET /api/docs` documents everything.
Shot-filter endpoints accept `scope=all|latest`, `club`, inclusive `from`/`to` ISO
dates, and the legacy `since` lower bound (an ISO date or relative window such as
`30d`). Explicit date bounds select a bounded range and cannot be combined with
`scope=latest`; reversed ranges and conflicting `since`/`from` values are rejected.
Latest means the latest visible practice **date**, including multiple reports on
that day. The Overview's report and date counts reflect its filters; opening a
club from that table keeps the same date selection.
The same parameters are documented
in OpenAPI at `/api/openapi.json`.

`GET /api/trends` returns the pooled rolling rows and per-club descriptive
summary used by `/trends`. With `period_a_from`, `period_a_to`, `period_b_from`
and `period_b_to`, it also returns the aligned comparison for two disjoint
inclusive ISO ranges; the rolling view itself continues to use the shared
scope/date filters.

`GET /api/gapping` returns the same club-lane view used by `/gapping`. Besides
the shared scope/date parameters it accepts `mode=centre|all` (default
`centre`) and, on this endpoint only, `club` filters the view to a single lane;
the adjacent-gap context always comes from the full-bag club order. A centre
strike is a finite impact pair with
`hypot(impact_offset_m, impact_height_m) <= 16 mm` (boundary inclusive);
a missing impact pair is simply not a centre strike. Lane stats are the median
and p20–p80 of the finite carries (centre strikes, or every shot in `all`
mode); the signed gap is the difference of adjacent lane medians in the
longest-to-shortest order, never bridged across a club with no shots. Hidden
shots stay excluded like everywhere else. These are fitting observations, not
automatic loft-change prescriptions.

`GET /api/impact` returns the raw impact payload used by `/impact`, including
`points`, `shot_list`, `counts`, `summary`, `date_range`, `family` and the exact
coordinate `orientation`. It accepts the same `scope`, `club`, inclusive `from`/
`to`, and legacy `since` filters as `/api/shots`. Stored `impact_offset` and
`impact_height` remain in metres in the database; API display fields ending in
`_mm` are stored metres multiplied by 1000. A row with either coordinate missing,
non-numeric, NaN or infinite stays in `filtered` but is excluded from `usable`
and reported in `excluded`. The semantic list is capped at 200 rows while all
aggregate counts remain exact. No KDE/density values are shipped in this release.

### Club order

Every list of clubs — the stats table, chart lanes, legends, map toggles and the
shots filter dropdown — runs longest club first: driver, woods (3W → 7W),
hybrids, irons (3-iron → 9-iron), wedges from the lowest loft up (PW → 60°),
putter, and anything unrecognizable last. Order comes from the club name
itself, so a mis-hit session can never shuffle a 4 Iron out of place.

### Hiding bad shots

Every session page (`/report/<id>`) has a **Manage shots** panel: tick shots and
**Hide** them, or remove the whole import. A hidden shot leaves every stat, chart,
map, and CSV immediately — and stays hidden through re-scrapes and database rebuilds,
because the database remembers it as a tombstone. The panel also lists everything
hidden for that report with its full data, so you can **Unhide** any of them later.

You can also hide straight from the dispersion map: **click any shot dot** to open a
sidebar with its full details and a Hide button.

### Import requirements

Shots without a finite club speed are skipped when reports are imported or written,
including scrapes, direct appends, raw-database rebuilds, and restores from the raw
archive. This applies to
missing, NaN, infinite, and non-numeric `ClubSpeed` values. Other optional fields,
including impact coordinates and smash factor, may still be missing. The verbatim
raw report is retained for inspection, but skipped shots do not enter ShotLedger's
shot table or its statistics. Rebuild an existing database with **Rebuild database**
to apply the rule to previously imported reports that still have archived raw JSON.

Local-only by design: binds 127.0.0.1 and has no auth — don't expose it on your network.

### Developing with auto-reload

```bash
uv run shotledger serve --reload    # restarts the server when Python files change
```

Uvicorn's reloader watches this directory for `.py` changes only, so editing the
Jinja templates or the CSS/JS inside them won't restart anything. To watch those
too, run uvicorn directly:

```bash
uv run uvicorn shotledger.web_app:app --reload \
  --reload-extension .jinja --reload-extension .html \
  --reload-extension .css --reload-extension .js
```

Both restart the *server*, not your browser — hit ⌘R after a change.

## Configuration

Everything is configured by environment variable (or a `serve` flag); there is no config file.

| Setting | Env var | Flag | Default | Meaning |
| --- | --- | --- | --- | --- |
| Data directory | `SHOTLEDGER_DATA_DIR` | `--data-dir` | `./data` | SQLite db + `raw/` report JSON. **The history.** |
| Raw-JSON archive | `SHOTLEDGER_ARCHIVE_DIR` | — | *unset = off* | Extra copy of every scraped report's full raw JSON, written to separate storage |
| Bind address | `SHOTLEDGER_HOST` | `serve --host` | `127.0.0.1` | Keep it loopback unless you've added auth |
| Port | `SHOTLEDGER_PORT` | `serve --port` | `8321` | |
| Reports API URL | `SHOTLEDGER_API_URL` | — | TrackMan's API | Override for tests/mocks |
| Mirror report pages | `SHOTLEDGER_MIRROR` | — | `auto` | `auto` saves an offline copy of each report page while scraping (off unless the reports API really is TrackMan's); `on` / `off` force it |

Env vars are read at process start, so restart after changing one. `SHOTLEDGER_DATA_DIR`
is read before argument parsing, which is why the container can set it without a flag.

### Long-term raw JSON archive

`SHOTLEDGER_ARCHIVE_DIR` is the belt-and-braces copy: after a scrape succeeds, the
**entire raw API response** — verbatim, unmodified, all ~38 shot fields plus the
ball/club 3D trajectory arrays, video references, environment and device data that
never make it into the SQLite table — is written to
`$SHOTLEDGER_ARCHIVE_DIR/<report-id>.json`.

Point it at a mounted share or NAS so the JSON survives the app, the container, and
the database — set `SHOTLEDGER_ARCHIVE_DIR` before starting the app and every scrape
writes its copy there.

Behaviour worth knowing:

- **It only writes on success.** A failed fetch or parse writes nothing anywhere.
- **It never blocks a scrape.** If the archive path is unwritable (unmounted NAS,
  full disk, wrong permissions) you get `warning: could not archive report <id> …`
  on stderr and the scrape still commits to the data dir. Losing the archive copy is
  bad; losing the scrape is worse.
- **Directories are created for you**, and `~` is expanded. Relative paths resolve
  against the current directory — use absolute paths in Docker.
- Re-scraping a report rewrites its archive file with the same content (idempotent).
- Tests run against this same history: the suite reads `raw/` (at the repo root,
  alongside `data/`) through the adapter in `tests/raw_archive.py`, verifies it against
  `tests/raw_archive_manifest.json`, and copies reports into temp stores — see
  [Tests](#tests).

### When the share links expire

TrackMan share URLs stop working, and a report you cannot open is a session you cannot
re-scrape. Two things keep the history readable:

**The link archive** (`/links`) keeps every URL you've ever
scraped next to the date it was first archived and whether it still resolves. A scrape
refreshes it; **Check links** re-opens each link and records the result. A link that once
resolved is never downgraded to *expired* by a later failed check — knowing a URL worked
is the more useful fact — and `last_seen_at` keeps the day it worked. `links.jsonl` is
one report per line, so archives from two machines merge by report id
(`archive.merge_links_jsonl`) instead of fighting in a merge conflict.

**The mirror** (`/mirrors`) saves a page that runs TrackMan's own
report UI against your archived JSON: the app shell and its bundles are copied once into
`data/mirror/app/`, every TrackMan API host in them is rewritten to a same-origin prefix
ShotLedger serves, and each report page carries its payload inline. Open `/<report-id>`
from the dashboard; **Mirror what's missing** and **Rebuild all pages** on `/mirrors`
write pages for everything in `data/raw`.

- **The JSON is what's preserved.** If `data/raw/<report-id>.json` exists, the mirror
  page can always be rebuilt; the page itself is generated state.
- **Impact videos are not mirrored.** TrackMan will not serve them without a login, so a
  mirrored report has every number and chart, and no swing video.
- **The mirror is skipped when the reports API isn't TrackMan's** (`SHOTLEDGER_API_URL`
  pointed at a mock or a proxy), so tests and alternate setups never copy someone
  else's app shell — `SHOTLEDGER_MIRROR=off` forces it off, `=on` forces it on.
- Reports scraped before URLs were stored still appear, with a share URL rebuilt from the
  report id and the normalization settings on file, marked as such.

## What you get

Per club: shots, longest / avg / middle (median) / typical carry (Middle 60) /
shortest carry, left/right bias (`avg_side`, trimmed mean so a shank can't skew it),
dispersion size (`side_stdev`), and push/pull counts. **Typical carry (Middle 60)**
is the mean after removing the shortest and longest 20% of shots (or the plain mean
with fewer than five measured carries); it estimates central distance, not spread.
The carry chart shows every finite carry and the observed shortest–longest range;
Typical carry is drawn from five finite carries, and the p20–p80 band from 20.
The tables expose `carry_p20` / `carry_p80` when that band is supported.
The club summary's `avg_side` trims both tails; the history's `avg_side` is the
arithmetic mean for the date. Sample spread is unavailable below two measurements.

Everything viewable is exportable from the browser: the Shots page downloads
`shots.csv` for the current filter, and `/links.csv` / `/links.jsonl` carry the link
archive.

## The aim window

Per club, the app computes the rectangular **yard box your club has actually
covered**, bounded by your own most-left, most-right, shortest and longest shots:

```
        side_left_yd ──┐  ┌── side_right_yd
                       │  │     ← width_yd
   carry_short_yd ─ ─ ─┼──┼─ ─ ─
                       │× │     ← aim at the × (box centre)
   carry_long_yd  ─ ─ ─┼──┼─ ─ ─
                       │  │     ← depth_yd
```

| Field | Meaning |
| --- | --- |
| `side_left_yd` / `side_right_yd` | your most-left / most-right carry offset (− left, + right) |
| `carry_short_yd` / `carry_long_yd` | your shortest / longest carry |
| `width_yd` / `depth_yd` | the box's side-to-side and front-to-back size |
| `aim_side_yd` / `aim_carry_yd` | the centre of the box — aim here and the box sits around you |
| `robust_*` | the same box with your worst few shots excluded |

It makes **no distribution assumption** — it is literally what you hit, which is why
it's the simplest thing to aim with: stand so the width clears the trouble on both
sides, and read the depth to know whether the front bunker or the back of the green
is the real threat.

**Window vs the oval.** The window summarizes observed extremes. Each ellipse
extends one or two sample standard deviations along each axis. It neither
estimates joint coverage nor bounds future misses. For compatibility, existing
API keys ending in `_68`/`_95` and zone preferences `68`/`95` still select the
1σ/2σ geometry. `worst_case_from_aim_yd` is twice the wider axis's standard
deviation; `worst_case_from_target_yd` adds the absolute mean side bias.

The same data is served at `GET /api/dispersion/window`.

## Data layout

- `data/raw/<report-id>.json` — verbatim API responses (source of truth)
- `data/shotledger.db` — SQLite: `reports` + `shots` tables, append per scrape; plus
  `hidden_shots` tombstones for shots you removed (see
  [Hiding bad shots](#hiding-bad-shots))
- `data/prefs.json` — your dashboard view preferences
- `data/links.csv` / `data/links.jsonl` — every share URL you've scraped, with the
  date it was first archived and whether it still opens. Rewritten after each scrape;
  the JSONL is one report per line so two machines' archives merge cleanly in git
- `data/mirror/` — the copied TrackMan report app (`app/`) and one page per report,
  which opens that report from `data/raw` with no link and no login. Generated state:
  delete it and **Rebuild all pages** on `/mirrors` recreates it
- `<archive-dir>/<report-id>.json` — optional long-term copy of the raw JSON
  (`SHOTLEDGER_ARCHIVE_DIR`, see [Configuration](#configuration))

**None of `data/` is source code and none of it is in the container image.** It is
runtime state that must outlive both the process and the container.

Distance and speed values are converted to **yards / mph** (TrackMan's API serves
metric); impact offset/height remain in **metres** in storage and are converted to
millimetres only for impact display. Side signs follow TrackMan: negative = left,
positive = right (for a right-handed player).
The shot table captures ~38 columns — distances, speeds, spin (rate, axis, loft,
index), launch/direction/landing angles, curve, peak height, low point, impact,
smash, club category, handedness, and tee position. Everything else in the report
(ball + club 3D trajectory point arrays, video references, player, device, settings)
lives in the raw JSON archive; add any of it to the queryable table later by
extending `parser.SHOT_COLUMNS` and pressing **Rebuild database** on `/links`.

## Container image

CI builds the image and publishes it to GitHub Container Registry — see
[`.github/workflows/docker.yml`](.github/workflows/docker.yml). Nothing to configure:
the workflow authenticates with the built-in `GITHUB_TOKEN`.

| Trigger | Tags published |
| --- | --- |
| Push to `main` | `:latest`, `:<git-sha>` |
| Push tag `v1.2.3` | `:v1.2.3`, `:v1.2`, `:v1` |
| Pull request | built and smoke-tested, not pushed |

```
ghcr.io/petecheslock/shotledger:latest
```

To publish a pinned version, push a semver tag — CI builds it and emits `:v1.2.3`,
`:v1.2` and `:v1`:

```bash
git tag v1.0.0 && git push origin v1.0.0
```

The image is `python:3.12-slim` + the installed package, runs as the non-root user
`shotledger` (uid 10001), listens on 8321, and has a `HEALTHCHECK` that polls
`/healthz`. The entrypoint is `shotledger` and the default command is `serve`; there
is nothing else to run — the app is the interface.

The image contains **no data**. `/data` and `/archive` are empty directories meant to
be volumes.

## Running it on another host

The app is local-only by design and has **no auth**. Keep it on loopback and reach it
over an SSH tunnel rather than exposing 8321.

### 1. Pull the image

The package is **public**, so no login is required:

```bash
docker pull ghcr.io/petecheslock/shotledger:latest
```

Published tags: `latest` and `main` (every push to main), `main-<sha>` (exact pin),
plus `v1.2.3` / `v1.2` / `v1` when you push a version tag.

Podman works identically: `podman pull ghcr.io/petecheslock/shotledger:latest`.

If the package is ever made private again, log in once with a GitHub PAT scoped to
`read:packages`:

```bash
echo "<github-pat>" | docker login ghcr.io -u <your-github-username> --password-stdin
```

### 2. Create the directories that hold the history

This is the part that must not be skipped — a container started without these
volumes loses every shot on its next `docker rm`:

```bash
mkdir -p ~/shotledger/{data,archive}
```

| Host directory | Mount | What lives there | Lose it and |
| --- | --- | --- | --- |
| `~/shotledger/data` | `/data` | `shotledger.db`, `raw/*.json`, `prefs.json` | you lose the entire shot history (recoverable only if the archive still has the JSON) |
| `~/shotledger/archive` | `/archive` | one raw JSON per report, never rewritten by anything else | you lose the long-term copy; the db still works |

Both must be writable by uid 10001 (the user inside the image):

```bash
sudo chown -R 10001:10001 ~/shotledger/data ~/shotledger/archive
```

### 3. Start it

With compose ([`docker-compose.yml`](docker-compose.yml) in this repo — copy it to
`~/shotledger/docker-compose.yml`, which is where the relative volume paths resolve):

```bash
cd ~/shotledger && docker compose up -d
```

Or plain docker:

```bash
docker run -d --name shotledger --restart unless-stopped \
  -p 127.0.0.1:8321:8321 \
  -v ~/shotledger/data:/data \
  -v ~/shotledger/archive:/archive \
  -e SHOTLEDGER_DATA_DIR=/data \
  -e SHOTLEDGER_ARCHIVE_DIR=/archive \
  ghcr.io/petecheslock/shotledger:latest
```

`SHOTLEDGER_HOST` is already `0.0.0.0` in the image (required for port mapping); the
`127.0.0.1:` prefix on `-p` is what keeps the host loopback-only. `-p 8321:8321`
instead would put an unauthenticated app on your LAN.

**Podman notes.** Pull and run work identically. `podman compose` does *not*: it is a
shim that needs a compose provider installed separately (`podman-compose`, or
`docker-compose`), and fails with `exec: "docker-compose": stat …: no such file or
directory` if none is present. Either install one, or use the `podman run` form of the
command above. On SELinux hosts (Fedora/RHEL) append `:z` to each `-v` so uid 10001 can
write the mounts: `-v ~/shotledger/data:/data:z`.

### Checking on the container

The image's `ENTRYPOINT` is `shotledger` and its `CMD` is `serve` — the app does the
rest, so there are no maintenance commands to run inside it. When you do `exec` into
it, remember the entrypoint does **not** apply to `exec`:

```bash
docker exec shotledger python -c "…"   # python is on PATH
docker logs --tail 50 shotledger       # serve logs
curl -fsS http://127.0.0.1:8321/healthz  # {"status":"ok"}
```

`GET /healthz` returns `{"status":"ok"}` and is what the image's `HEALTHCHECK` polls
(30s interval, 10s start period). First start can take ~10s, so an early failed probe is
normal.

### 4. Reach it

```bash
ssh -N -L 8321:127.0.0.1:8321 user@that-host
# then open http://127.0.0.1:8321 locally
```

### Migrating an existing library

Copy the contents of your laptop's `data/` into the host's data directory — the db
path is relative to the data dir, so nothing needs rewriting:

```bash
rsync -av ./data/ user@that-host:~/shotledger/data/
docker restart shotledger
```

Then re-point the archive somewhere durable (`SHOTLEDGER_ARCHIVE_DIR` + volume) and
restart. Share links may have expired, but `data/raw/` means the JSON you already
have is safe, and **Rebuild database** on `/links` can regenerate the db from it.

### Restoring the shot history

A fresh clone has **no shots**: `data/` is gitignored and absent from every commit, and
the image ships no data. The share URLs are the source of truth — the API needs no login:
paste them on the **Scrape** page.

If the database is lost but you still have the JSON (`data/raw/` or the archive dir),
restore without touching the network — each raw file is a verbatim report, so this
rebuilds everything the db held:

```bash
cp /path/to/archive/*.json ./data/raw/
uv run shotledger serve   # then press "Rebuild database" on /links
```

For an existing library, **Links → Rebuild database** also re-reads contact
measurements skipped by older parsers and reconciles activity/share IDs from
archived reports. Refreshing a report replaces its visible shots with the latest
source snapshot; local hides remain in effect. A shot removed or hidden upstream
cannot be restored locally unless it returns in a subsequent source snapshot.

To bring hidden shots back with the rest, clear the tombstones first
(`DELETE FROM hidden_shots` in `shotledger.db`) and then rebuild.

The raw JSON stores its report `Id` but **not** its share URL, so a rebuilt library cannot
tell you which link to re-scrape. Save the URLs separately when you first scrape them.
Verify any restore on the Overview page.

### Upgrading

```bash
docker pull ghcr.io/petecheslock/shotledger:latest
docker stop shotledger && docker rm shotledger
cd ~/shotledger && docker compose up -d
```

Data is untouched — it is on the host, not in the image. Pin a specific tag
(`:v1.2.3`) instead of `:latest` if you'd rather control upgrades explicitly.

### Backups

Back up `~/shotledger/data` and `~/shotledger/archive` — that's the whole application
state. To snapshot the SQLite db safely while the app is running (the `backup` API
copies page-by-page, so it won't hand you a half-written file mid-request):

```bash
docker exec shotledger python -c "
import sqlite3
src = sqlite3.connect('/data/shotledger.db')
dst = sqlite3.connect('/data/shotledger.backup.db')
src.backup(dst)
print('backed up', dst.execute('select count(*) from shots').fetchone()[0], 'shots')
"
```

Or stop the container first and copy the directory. `archive/` is append-only JSON, so
it copies cleanly any time.

## Tests

```bash
uv run pytest
```

The suite runs against your **real raw archive** (the private `raw/` directory at the
repo root): the reports, stores, and dashboards the tests exercise are copies of the
actual history, verified byte-for-byte against the checksum manifest at
`tests/raw_archive_manifest.json` and staged into throwaway temp dirs.
Nothing is fetched — the reports API is always a local mock, no test writes to `raw/`
or `data/`, and no external database is used. On a machine without the archive (a
fresh public clone, CI) the raw-backed tests **skip explicitly** and only the synthetic
unit coverage runs.

## Notes

- Share links can expire; raw JSON is archived on scrape, so already-collected data is safe.
- **`data/` is not in the repo, by design.** The db and `raw/*.json` are gitignored and
  absent from every commit, so nothing here reveals real shots and a fresh clone starts
  empty. See [Restoring the shot history](#restoring-the-shot-history).
- **Tests read the private archive; they never publish it.** The old
  `tests/fixtures/sample_report.json` was a copy of one real report whose shot ids and
  in-payload player name were *not* actually scrubbed — that "synthetic" fixture has
  been deleted. Tests now load `raw/` directly through `tests/raw_archive.py`, which
  verifies every file against the committed checksum manifest (hashes and sizes only —
  no shot data) and copies reports into temp stores. Keep `raw/` itself out of git, as
  `data/` already is.
- Because the repo is public, assume anything you commit here is published permanently;
  history rewriting after the fact is expensive and does not unpublish old clones.
- Normalization params (`nd_ballType`, `nd_altitude`, `nd_temperature`) are read from
  the URL and sent to the API, and stored per report for apples-to-apples comparisons.
- Distances are auto-detected as metres or millimetres (TrackMan changed units between
  releases) via magnitude heuristics in `src/shotledger/units.py`.
- Design docs are in [`docs/plans/`](docs/plans) — the scraper, the web app, the
  dispersion views, and the fairway map. They predate some of the code, so trust the code
  and this README where they disagree; they're still the fastest way to understand *why*
  a piece is shaped the way it is.

## License

MIT — see [LICENSE](LICENSE).
