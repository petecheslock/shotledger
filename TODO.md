# TODO

## Current feature set (as of December 2026)

The product is the README's one sentence: scrape TrackMan reports into SQLite,
keep the raw JSON, and browse distance / dispersion / strike / gapping with
CSV export and shot hiding. Views: **Overview** (stats, carry lanes, gapping
lanes, fairway map), **Dispersion**, **Impact**, **Shots**, **Links**,
**Mirrors**, **Scrape**, **System**.

Completed cycles (details in git history and `docs/plans/`):

- Global club ordering (`clubs.py`); Middle 60 terminology; bounded
  `from`/`to` date filtering with validation and OpenAPI docs.
- API-first (CLI is serve-only); hide/unhide tombstones; link archive;
  offline mirror; raw-archive-backed tests.
- Carry lanes with finite-shot evidence, Typical carry and p20–p80 gates.
- Shared All shots / Centre strikes toggle (16 mm radial) across Dispersion,
  Impact and the Overview gapping lanes.

Removed as over-engineered for the goal (Dec 2026):

- **Face-density subsystem** — the procedural `faceart` rasters, the invented
  club-head outlines, and the never-released density heatmap. Impact now draws
  dots over calibrated club photographs instead (`web/static/faces/`); the
  calibration is precomputed into `faces.json`, so there is still no Pillow
  dependency at runtime or build time.
- **Trends** — page, `/api/trends`, `/api/dispersion/history`, `rolling()`,
  `improvement()`, `trend_lines()`, `rolling_spread()`. Pooled rolling and
  period comparisons were statistically underpowered on real data (best club:
  8 sessions) and duplicated the current-scope Dispersion picture.
- **Standalone Gapping page** — merged into Overview behind the shared
  toggle; `/api/gapping` remains.

## Open bugs

- [ ] **One shot has a carry of 0.0064 yd** (5 Iron, 2026-11-24) — a TrackMan
  mis-detection that survives every filter. Consider a minimum-carry sanity
  filter at ingest.
- [ ] **`_club_stats` centres the side robust-mask on the mean** but the carry
  mask on the median, while `aim_window` uses the median for both. Mean-centring
  is a weaker basis for outlier rejection. Low impact; align on the median if
  that code is revisited.

## Parking lot

- **Chat assistant ("ask my shot data")** over the local OpenAI-compatible
  endpoint — see `docs/plans/2026-12-22-roadmap-deep-analysis.md` for the
  llama.cpp tool-calling gate (`--jinja`, `/props` check). Not started; the
  2026-12-23 redesign lists chat as an explicit non-goal, so treat this as a
  later experiment, not roadmap.
- Personal remembered-shot recall validation (needs stored labels).

Historical research behind earlier decisions lives in
[`docs/plans/`](docs/plans/).
