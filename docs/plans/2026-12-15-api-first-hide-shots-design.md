# API-first + Hide/Unhide Shots — Design

Date: 2026-12-15
Status: approved

## Goals

1. **API-first:** the web app's API is the only interface. Remove every CLI command
   except launching the app (`shotledger serve`). Bad-shot cleanup becomes a real
   feature: shots can be hidden per report and un-hidden later; the raw JSON stays
   untouched.
2. **Hide from the map:** clicking a shot dot on a fairway dispersion map opens a
   sidebar with that shot's full details and a Hide button — removing shots
   visually, TrackMan-style.

## Section 1 — CLI removal

`cli.py` keeps only the click group + `serve`. Deleted commands: `scrape`, `list`,
`archive-links`, `mirror`, `analyze`, `trends`, `dispersion`, `rebuild`. Also deleted:
`charts.py` (matplotlib PNGs existed only for `analyze`/`trends`; the web app uses
Plotly) and the `--data-dir`/`--output-dir`/`_run_output_dir` plumbing.

- `serve` keeps `--host/--port/--reload`; data dir from `$SHOTLEDGER_DATA_DIR`
  (default `./data`), exactly as today.
- `pyproject.toml`: drop `matplotlib`; keep `click` (serve uses it) and the
  `shotledger` console script (Docker `ENTRYPOINT ["shotledger"] CMD ["serve"]`
  depends on it).
- Underlying library functions (`ingest`, `archive_links`, `mirror_all`, stats and
  dispersion math) all stay — the web layer uses them. Only CLI wrappers die.

Capabilities that existed **only** in the CLI get web endpoints:

- `POST /api/reports/rebuild` — `Store.rebuild_from_raw(data/raw)`; returns
  `{"rebuilt": n}`. Was `shotledger rebuild`.
- `POST /api/mirror/rebuild` — `mirror_all(only_missing=False)`, backing a
  "Rebuild all mirrors" button on `/mirrors`. Was `shotledger mirror --all`.

Everything else already had an endpoint or page (scrape, mirror-missing, link check,
CSV/JSONL exports).

Tests: delete `tests/test_cli.py`; cover new endpoints in `test_api.py`.
`test_serve_env.py` stays.

## Section 2 — Data model

```sql
CREATE TABLE IF NOT EXISTS hidden_shots (
    report_id TEXT NOT NULL,
    shot_id   TEXT NOT NULL,
    hidden_at TEXT NOT NULL,     -- UTC ISO; for ordering/display
    PRIMARY KEY (report_id, shot_id)
);
```

A **hidden shot = deleted from `shots` + tombstone in `hidden_shots`**. Deleting the
row makes every existing read path correct with zero changes (pages, API, stats,
dispersion, exports all query `shots`), and hide is reversible because the raw JSON
plus the tombstone can reconstruct the row.

`Store` methods:

- `hide_shots(report_id, shot_ids) -> int` — `INSERT OR IGNORE` tombstones, delete
  the rows from `shots`. Idempotent.
- `unhide_shots(report_id, shot_ids) -> int` — parse `data/raw/{report_id}.json`
  with the report's stored ball/altitude/temperature metadata, re-insert the named
  rows via `append_shots` (tombstones still set → skip logic must not fire for the
  very ids being unhidden: delete tombstones first, then append within the same
  Store flow), remove tombstones. Errors clearly if the raw file is missing.
- `hidden_shots(report_id) -> pd.DataFrame` — tombstone rows.
- `visible_shot_count(report_id) -> int` — keeps `reports.shot_count` truthful;
  refreshed after every hide/unhide.

**The chokepoint:** `append_shots()` skips any incoming row whose
`(report_id, shot_id)` has a tombstone. One guard covers re-scrape,
`rebuild_from_raw`, and any future write path — "deleted means stays deleted" is a
storage-level guarantee.

## Section 3 — API + report-page manage UI

API (in `api.py`):

- `GET /api/reports/{report_id}/shots` — visible shots.
- `GET /api/reports/{report_id}/shots/hidden` — hidden shots **with full metric
  data**: tombstones joined against the raw JSON, plus `hidden_at`, so you can read
  exactly what you deleted before deciding.
- `GET /api/shots/{report_id}/{shot_id}` — one shot's full row (backing the map
  sidebar). 404 if hidden or unknown.
- `POST /api/reports/{report_id}/shots/hide` — `{"shot_ids": [...]}` →
  `{"hidden": n, "remaining": total}`.
- `POST /api/reports/{report_id}/shots/unhide` — `{"shot_ids": [...]}` →
  `{"restored": n, "visible": total}`.
- Zero valid ids → 400; missing raw file → clear 5xx. POSTs are
  origin-checked like the others.

Report page (`/report/{id}`) — **Manage shots** panel below the charts:

1. Visible shots table: checkbox per row (select-all), columns: time, club, carry,
   side, total, spin; **Hide selected** button (confirm), then reload — stats,
   fairway map, and CSV exports reflect it immediately.
2. Hidden shots section (rendered when non-empty): same columns, greyed rows,
   `hidden at` timestamp, **Unhide** per row (and select-all unhide). This is the
   "see deleted shots, undelete" surface, available on every visit.
3. **Remove all shots from this report** — bulk hide; the report/link row stays
   with 0 shots.

Server-rendered Jinja + small inline JS, matching the app's style.

## Section 4 — Click-a-shot sidebar on the dispersion map

- `_club_scatter` `customdata` becomes
  `[shot_id, report_id, club, session_date, carry, side]` (short fields only; the
  full row comes from the API so the figure JSON stays lean).
- Clicking a dot opens a fixed-position right slide-over (plain CSS + a few lines
  of JS in `base.html.jinja`): header (club, date, time, link to `/report/{id}`)
  and a labelled details list from `columns.LABELS` — the "adjust details later"
  surface — plus **Hide this shot** → same hide endpoint → reload. Close via ✕ or
  Esc.
- Context rule: the Overview fairway overlays many reports, so the sidebar shows
  the owning report and hides that exact `(report_id, shot_id)`; the per-report
  fairway hides within that report. Same mechanism both places.

## Section 5 — Errors, tests, docs

- Missing raw JSON on unhide: endpoint errors clearly; the manage panel disables
  unhide for that report with a reason.
- Hide/unhide run inside one sqlite transaction, so no row is deleted without its
  tombstone.
- `test_store.py`: idempotency; tombstone skip in `append_shots` and
  `rebuild_from_raw`; unhide round-trip restores exact values; `shot_count`
  refresh. `test_api.py`: new endpoints incl. 400/404/missing-raw and
  rebuild/mirror-rebuild. `test_pages.py`: manage panel + buttons.
  `test_fairway.py`: customdata shape.
- README: CLI table and `output/` artifacts sections removed; quick-start is
  install → `shotledger serve` → open the app; docker unchanged except the
  `./output` comment; hide/unhide documented; recovery note (clear `hidden_shots`
  + rebuild restores everything). Historical `docs/plans/*` are left as-is.

## Not doing (YAGNI)

Bulk-delete across reports; restore-history UI beyond the per-report hidden list;
CLI parity; soft-delete flags on `shots` itself.

## Future candidates

- Configurable sidebar details (user triage).
- Hide from the Shots page table as well.
