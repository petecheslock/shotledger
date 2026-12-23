# TODO

## Active roadmap — implementation order

| Order | Deliverable | Ready when |
|---|---|---|
| Done | Correct the dispersion labels | Both maps now label 1σ/2σ per-axis spread. Existing API and preference keys remain compatible. |
| Done | **4. Carry by club** | Overview and Report show the same finite carries, count, range and Typical carry as the table; sparse clubs remain readable. |
| Done | **10. Personal strike profile and gapping** | Contact-first radial profiles, outcomes over time, missing-impact counts, period comparisons, shot details and adjacent gaps are implemented. Speed and handicap are context only. Personal remembered-shot recall remains a validation follow-up because no labels are stored. |
| Done | **6. Trends** | Pooled rolling views use calendar dates and gap breaks; explicit disjoint ranges compare the same per-club metrics with shot counts and distinct practice dates. Only observed changes are reported. |
| 5 | **9. Impact — raw release complete; density blocked** | Raw dots on a neutral millimetre grid, conversion/orientation evidence, missing counts, summaries and API are implemented. Shot details open by selecting a dot; no individual-shot table. Do not release density until browser and accessibility checks can be completed. |
| 6 | **7. Chat** | Demonstrate one complete read-only question → tool → result → answer on the intended endpoint before building the UI. |

**Closed:** 1–4 (ordering, terminology, date scope, carry lanes), 5 (map controls), 6 (descriptive pooled Trends and explicit period comparisons), 8 (accepted equal-scale layout), 10 (contact-first strike profile and gapping; personal recall validation remains documented as a follow-up). The dispersion label correction is independent of the layout decision.

[Implementation review: evidence, sequence and release checks](docs/plans/2026-12-22-implementation-review.md) · [Current gapping contract and fixture results](docs/plans/2026-12-22-well-struck-gapping-design.md#current-build-contract)

## Historical backlog and investigation notes

The active roadmap above supersedes older status notes, sample policies and proposed execution orders below. The historical measurements are retained for comparison; they are not acceptance criteria.

Technical items are listed **in planned execution order** (structural dependencies
first). Planned features have independent numbers; the current execution order
with reasoning is at the bottom.

> 2026-12-22: statuses below were audited against the current code. The detailed
> notes underneath each item are historical research; where they disagree with
> the status note, **the status note and current code take precedence**.
>
> **2026-12-22 (second pass): a deeper analysis validated the open items against
> external research and against the real `data/shotledger.db` (425 shots, 20
> sessions). Several specifications did not survive that contact.** Findings are
> in [`docs/plans/2026-12-22-roadmap-deep-analysis.md`](docs/plans/2026-12-22-roadmap-deep-analysis.md)
> and are summarized into the affected items below. Headlines:
> - **Item 10's filter returns 7 shots on real data** and would ship a blank page;
>   criteria replaced (see item 10).
> - **Item 6's per-session trend statistics are underpowered** — the best-covered
>   club has 8 sessions; scope narrowed to pooled shot-level.
> - **Item 9's packaging risk does not exist** — gate closed, no `pyproject.toml`
>   change needed.
> - **Items 4 and 6 budget work on `charts.py`/matplotlib, which no longer exist.**
> - **All line references below have drifted** (figures.py by ~180 lines) and
>   `dispersion_pattern()` has been deleted. Treat every `file.py:NN` in this
>   file as a stale hint, not a location.
>

> **Current status:** items 1, 2, 3, 4, and 6 are done; item 5 is done in
> substance; item 7 is not implemented. Item 8 remains open only
> if the originally proposed tall vertical corridor is still wanted—the current
> implementation instead uses a rotated horizontal map with equal axis scaling.
> Item 9 (club-face impact heatmap) has completed research and design; it is not
> implemented. Item 10 (well-struck gapping) is also researched but awaiting the
> owner's 50° wedge club-speed range.
>
> Key global notes:
> - All figures are hand-built **JSON dicts** rendered by Plotly **2.35.2 from
>   CDN**. Anything emitted must be JSON-serializable; there is no plotly Python
>   package and no `scipy`.
> - Storage is **SQLite only**. `session_date` is TEXT `YYYY-MM-DD`, so ISO string
>   comparisons are safe.
> - The CLI is now serve-only; historical references to `analyze`, `trends`, and
>   `dispersion` CLI commands do not describe the current interface.
>
> ### Completed since the last audit
>
> - **Items 2 and 3:** standardized Middle 60 terminology and explanations;
>   completed bounded date filtering, validation, legacy `since` handling,
>   OpenAPI parameter documentation, and filter-preserving page/CSV links.
> - **Regression coverage:** added store, API, page, stats, and OpenAPI tests for
>   those changes.
> - **Sample data:** created `/tmp/shotledger-sample/shotledger.db` with 120 shots
>   across 2026-01-15, 2026-06-15, and 2026-12-01 for isolated API testing. The
>   project's real data directory was not modified.
>   **2026-12-22: `/tmp/shotledger-sample/` no longer existed** (`/tmp` is
>   ephemeral). **Resolved 2026-12-23 — fixtures removed entirely.** The
>   synthetic generator (`tests/make_sample_db.py`), the public fixture copy
>   (`sample_report.json`) and `tests/fixtures/` are gone. Tests run directly
>   against the private raw archive via `tests/raw_archive.py` (23 reports,
>   429 shots, sha256-verified against `tests/raw_archive_manifest.json`), and
>   the live database is rebuilt only from `raw/` (`store.rebuild_from_raw`).
>
> ### Verification still needed
>
> - Run the full pytest suite in an environment with `uv` and the project
>   dependencies installed.
> - Start the app with `SHOTLEDGER_DATA_DIR=/tmp/shotledger-sample` and run the
>   live HTTP/OpenAPI checks. This sandbox could not install or import the
>   required FastAPI/pandas/uvicorn dependencies, so the live server was not
>   started here.

## Bugs

- [x] **Side distances could be inflated ~1000× under a millimetre feed.**
  `distance_to_yd` guessed metres-vs-millimetres from each value's own
  magnitude (`> 2000` ⇒ mm). Valid for Carry ("never under ~30 m"), invalid for
  `CarrySide`/`TotalSide`, which are legitimately under 2 m — a 1.5 m side miss
  sent as 1500 mm would read as 1500 **metres** (1640 yd). Latent (the live feed
  is metric). Fixed 2026-12-22 with `units.scale_for_carry()`: the unit is
  decided once per shot from its carry and applied to all four distance fields.
  Tests: `tests/test_units.py`.
- [x] **Figures emitted NaN/Infinity into the templates.** `figures._num()`
  passed non-finite values through and `dispersion._r()` handled NaN but not
  Infinity; `/dispersion` was actively emitting a bare `NaN`. Not a live crash
  (figures embed as JS literals, where `NaN` is valid) but invalid JSON, so it
  would break under `JSON.parse`, a `<script type="application/json">` block, or
  item 9's planned payloads. Fixed 2026-12-22 — both map non-finite to `None`,
  which is also Plotly's gap marker. Tests: `tests/test_json_safety.py` plus
  page-level checks in `tests/test_pages.py`.
- [x] **`_trimmed_mean` was biased upward by missing values.** `np.sort` puts
  NaN last, making the trim asymmetric: it discarded a real low value while the
  NaN survived. `[1,2,3,NaN,5]` returned 3.33 instead of 2.75. Feeds
  `middle_60`, the headline "typical carry" statistic. Fixed 2026-12-22.
- [ ] **One shot has a carry of 0.0064 yd** (5 Iron, 2026-11-24) — a TrackMan
  mis-detection that survives every filter and is exactly the kind of value that
  makes `spread_pct` explode. Consider a minimum-carry sanity filter at ingest.
- [ ] **`_club_stats` centres the side robust-mask on the mean** but the carry
  mask on the median, while `aim_window` uses the median for both. Mean-centring
  is a weaker basis for outlier rejection. Low impact; align on the median if
  that code is revisited.

## Tech debt

- [x] **1. Global club ordering: driver → woods → hybrids → irons → wedges → putter**
  > 2026-12-18: **DONE.** `clubs.py` adds `club_sort_key` / `sort_clubs` /
  > `sort_values` — **longest club first**, the display the owner asked for:
  > driver → woods (3W → 7W) → hybrids → irons (3 → 9) → wedges low-to-high
  > loft (PW, 50°, GW, SW, 56°, 60°; `Degrees` spellings and PW/GW/AW/SW/LW
  > aliases included) → putter → unknown alphabetically, `Unknown` sentinel
  > last; name ties broken alphabetically, stable. Routed through:
  > `stats.club_stats` + `club_history` (the Club Stats table bug),
  > `dispersion.dispersion_stats` / `aim_zone` / `aim_window` /
  > `dispersion_history` / `improvement`, `figures`
  > (distance box lanes, dispersion scatter, landing overlay + fairway club
  > lists/palettes via `_clubs_in_longest_order`, trend/rolling legends),
  > `pages.py` Trends + Shots dropdowns, `ingest` result `clubs`.
  > `_gap_bands` still pairs adjacent clubs by carry (bands are yardage
  > intervals), matching the pre-existing behavior. `charts.py` no longer
  > exists (CLI is serve-only). Landing map keeps defaulting to the longest
  > club (`payload.default`) — its window is framed on that pattern. Tests:
  > new `test_clubs.py`; order assertions flipped in `test_stats.py`,
  > `test_dispersion.py`, `test_aim_window.py`, `test_fairway.py`.
  > Historical detail kept below for context; line numbers are pre-change.

  one canonical ordering (implemented longest-first: driver → … → wedges —
  see note). Currently there is no shared ordering — three different
  conventions are in play:
  - Sorted by avg carry descending: `stats.py:28` (club_stats),
    `dispersion.py:133,170,215` (dispersion_stats, aim_zone, aim_window),
    `charts.py:121-123` (`_clubs_by_avg`), `figures.py:24-25,352-353`
    (distance chart + fairway tabs/palette). Distance order mostly matches loft
    order but breaks on mislabeled clubs, blocks/putters, or small samples.
  - Alphabetical: `web/pages.py:101,115` (club dropdowns), `ingest.py:73`
    (ingest report `clubs` list), `dispersion.py:225` and `stats.py:57`
    (history frames sorted by club name), `parser.py:21` splits names like
    "Pitching Wedge" / "7 Iron" so alpha order ≠ bag order.
  - groupby default (alphabetical): chart series/legend in `charts.py:68,86`,
    `figures.py:36,428,447`, `dispersion.py:240`.

  Fix: add a single sort-key helper (e.g. `clubs.py::club_sort_key(club_name)`)
  parsing loft from the name — angle wedges (`60`, `56`, `GW`/`Gap`), `PW`,
  numbered irons, `H`/hybrids (e.g. "4 Hybrid"), numbered woods, driver — with
  a stable fallback bucket + name for unknowns (putters, blocks). Sort every
  club listing above through it, and reuse it for per-club colors
  (`figures.py:216-221` `_club_hue`) so palette follows bag order too.
  Consider using the existing `club_category` column (parser.py:91, TrackMan
  `DetectedClubCategory`) as a secondary key, but the name is more reliable
  than the detector for loft order.

  ### Expanded scope (verified 2026-12-04)

  Verified conventions in play today:
  - avg-carry desc: `stats.py:28`, `dispersion.py:133,170`, `charts.py:121-123`,
    `figures.py:24-25,352-353`, `_gap_bands` (see below).
  - alphabetical: `pages.py:101` (Trends club list — not the shots page) and
    `pages.py:115` (shots dropdown), `ingest.py:73`, `dispersion.py:225`.
  - groupby default: `charts.py:68,86`, `figures.py:36,428,447`,
    `dispersion.py:240` (`rolling`), `dispersion.py:265` (`improvement` row
    order).

  Additional touch points found (not in the original list):
  - `dispersion.py:215` (`aim_window`) sorts on **`aim_carry_yd`** (box
    midpoint), not avg carry — decide explicitly whether bag order supersedes
    the box midpoint; they differ when a club's box ≠ its mean.
  - `figures.py:327` — `_gap_bands` sorts the aim zone by avg_carry desc to
    find *adjacent* clubs for gap detection. Bag order changes which pairs are
    "consecutive", so gap bands can change; verify output on a real multi-club
    bag after the switch.
  - `figures.py:208-224` — `_club_palette`/`_club_hue` are **index-based**
    (`clubs.index(club)`), so colors automatically follow whatever order the
    caller passes. But `fairway_dispersion` calls `aim_zone(shots)` (which
    self-sorts avg-desc at `dispersion.py:170`) *and* computes `clubs`
    independently at `figures.py:352` — **both paths must go through
    `club_sort_key`** or tab colors and zone rows can disagree.
  - `dispersion.py:265` — `improvement()` iterates clubs in alphabetical
    groupby order; its summary-table row order should follow bag order too.

  Club-name universe the parser produces (`pretty_club`, `parser.py:20-24` —
  regex splits camelCase and digit→letter boundaries; names already containing
  spaces pass through unchanged):
  - Fixture names present: `Pitching Wedge`, `50 Wedge`, `7 Iron`, `8 Iron`
    (`sample_report.json`, 4 clubs × 10 shots, one session 2026-12-01).
    Tests also use `PW`, `6 Iron`, `Driver`.
  - Names the sort key must handle: angle wedges by number (`50 Wedge`, `60`)
    and by name (`Sand Wedge`, `Gap Wedge`, `GW`), `Pitching Wedge`/`PW`,
    numbered irons, hybrids (`4 Hybrid`, `U`/`U3`/`Utility wood`), woods
    (`3 Wood`), `Driver`, `Putter`, blockers, and the empty-name sentinel
    **`"Unknown"`** (`pretty_club` returns it for empty input).
  - `club_category` (`parser.py:91`) stores the raw TrackMan
    `DetectedClubCategory` string with **no normalization or enumerated
    values anywhere in the repo** — the only value observed is `"Iron"`
    (`test_parser.py:50`). Treat it as an unpinned upstream vocabulary;
    name-based loft parsing remains the primary key.

  Tests to update / known order assertions:
  - `test_stats.py:65-67` (`["7 Iron", "PW"]` avg-desc),
    `test_dispersion.py:187-191` (`["7 Iron", "PW"]` longest-first),
    `test_fairway.py:37-39` (tabs `["all", "7 Iron", "50 Wedge"]` — flips to
    `["all", "50 Wedge", "7 Iron"]` under bag order).
  - New tests needed: loft parsing for each name family above, unknown/putter
    fallback placement, stability (equal keys → name tiebreak), and a
    fixture gap: `sample_report.json` contains **no woods/driver/hybrid/putter
    rows** — add a synthetic multi-family frame for sort-key tests.

  Spec decisions to lock before coding:
  - Numeric sort key shape, e.g. `(family_rank, -loft)` with family ranks
    wedges < irons < hybrids < woods < driver < unknown, or a single descending
    "effective loft" scale with sentinels for driver/putter.
  - Unknown bucket: after driver, sub-sorted alphabetically; `"Unknown"` last.
  - No `clubs.py` module exists yet — it's new; export `club_sort_key` (and
    optionally `sort_clubs(df, column)` convenience).

  Touch points: new `clubs.py` + `stats.py`, `dispersion.py` (incl. `rolling`,
  `improvement`), `charts.py`, `figures.py` (incl. `_gap_bands` and both
  fairway club-list paths), `ingest.py`, `web/pages.py`, plus tests
  (`test_stats.py`, `test_dispersion.py`, `test_fairway.py`, new `test_clubs.py`).

  Structural position: **foundation** — nearly every visual item below consumes
  `club_sort_key` (palette, tabs, lanes, small multiples); doing it later means
  redoing each redesigned view twice.

- [x] **2. Consolidate "Middle 60%" vs "68%" on a single convention**
  > 2026-12-22: **DONE.** The established `middle_60` API field is now labelled
  > "Typical carry (Middle 60)" everywhere, with a shared explanation distinguishing
  > central distance from sigma-based spread. The glossary documents the small-sample
  > behaviour and the difference between its 20%-per-tail trim and robust dispersion's
  > deviation-ranked exclusion. README and page/glossary tests cover the convention.
  > The p20/p80 fields for item 4 remain a separate future task.

  Two similar-sounding percentages are used for different statistics, which reads
  like an inconsistency to users:
  - `stats.py:25` (`club_stats`) computes `middle_60` = trimmed mean of the middle
    60% of carries (drop top/bottom 20% each — TrackMan's "Middle 60" distance
    stat). Shown as "Middle 60%" in `overview.html.jinja`, `club.html.jinja`,
    `report.html.jinja`, README:132.
  - `dispersion.py` uses the Gaussian 68% convention (±1σ) for dispersion
    ellipses/circles (`semi_x_68`, `radius_68`, GLOSSARY "68% / 95% circle").

  Research conclusion: these are *not interchangeable* — industry practice uses a
  robust trimmed mean for **central distance** (outlier-resistant "what the club
  really flies") and σ/68% for **spread** (needs all shots; a σ estimated after
  removing tails understates dispersion). The fix is to keep both math concepts
  but make the naming/intent globally unambiguous:
  - Rename the distance stat and its label to make its role explicit
    (e.g. keep TrackMan's "Middle 60%" name everywhere, with the explanatory line
    from overview.html.jinja:34 in every view), OR rename to something like
    "Typical carry" — pick one convention globally.
  - Do NOT switch club stats to 68%-of-σ or dispersion to a middle-60 band
    (small samples make σ-based bands unstable, and trimmed σ underestimates spread).
  - Related inconsistency in the same area: dispersion's "robust" excludes the
    worst 10% (`dispersion.py:89`) while club_stats trims 20% per tail
    (`_trimmed_mean(s, 0.2)`); align the trim fraction or document why they differ.

  ### Expanded scope (verified 2026-12-04)

  Exact label locations ("Middle 60%"):
  `overview.html.jinja:24` (header; value at `:29`), `club.html.jinja:8` (card),
  `report.html.jinja:10` (header; value at `:15`), `README.md:132` (lowercase
  "middle-60%"). The one-line explanation to replicate is
  `overview.html.jinja:34`: "Middle 60%: average of the middle three-fifths of
  shots."

  GLOSSARY clarification: it is a **module-level list at `dispersion.py:14-77`**
  (not the docstring; the ±1σ/±2σ convention is docstring `:5`). The
  "68% / 95% circle" entry is at `:45-48`; it is rendered on the Dispersion
  page (`pages.py:137,160`) and coverage-tested by `test_dispersion.py:168-172`
  (asserts key terms present — update if terms are renamed).

  The trim inconsistency is deeper than a constant:
  - `stats._trimmed_mean(s, 0.2)` (`stats.py:34-41`): symmetric tail trim on a
    sorted array, `k = floor(0.2n)` **per tail** (40% total). Edge case: n≤4 →
    k=0 → equals plain mean (documented by `test_stats.py:60-62`); robustness
    only starts at n≥5.
  - `dispersion._robust_mask` (`dispersion.py:82-94`): excludes
    `floor(0.10·n)` **total**, ranked by absolute deviation from center, with a
    hard floor of keeping ≥ `_MIN_ROBUST_SHOTS = 8` and n≤3 untouched.
  Different semantics (tail-position vs deviation-ranked), so "align the trim"
  means choosing between (a) unifying fractions only and documenting the
  semantic difference, or (b) one shared helper — recommend (a): keep both
  algorithms (each suits its statistic) and state the difference in GLOSSARY.

  Rename-impact checklist (if the label changes from "Middle 60%"):
  - Internal column name `middle_60` (`stats.py:25`) vs display label —
    decide whether to rename the column too (touches `overview.html.jinja:29`,
    `club.html.jinja`, `report.html.jinja:15`, `test_stats.py:33-39`, and
    item 4's future annotations; item 7's data dictionary if shipped later).
  - Do **not** touch the 68%/95% copy: `dispersion.html.jinja:46,84,110-111`
    and the `"<club> 68%/95%"` trace names are spread metrics, separate from
    this distance label.
  - README "Stats" section (`README.md:132`) plus any GLOSSARY entry for
    Middle 60 (currently none — only the template caption explains it; adding
    a GLOSSARY entry is an option).

  Decision needed before item 4 builds: final display name **and** whether the
  annotation shows the trimmed mean (scalar) or the p20–p80 interval — item 4
  needs both, so `stats.py` will gain `middle_60_lo/mid/hi` (or similar)
  regardless; settle the naming scheme once, here.

  Touch points: `src/shotledger/stats.py`, `src/shotledger/dispersion.py`
  (GLOSSARY `:14-77` + docstring), the three templates under
  `src/shotledger/web/templates/`, `README.md`, `tests/test_stats.py`.

  Structural position: **vocabulary before visuals** — item 4 annotates the
  distance chart with this stat's final name, and item 7's chat system prompt
  needs the settled data dictionary; cheap now, expensive to rename later.

- [x] **3. Scope filter: add an end date (bounded from/to range), not just "since"**
  > 2026-12-22: **DONE.** Inclusive `from`/`to` filtering works through the store,
  > API, pages, shared toolbar, presets, scope links, and CSV export. Reversed ranges
  > are rejected; `scope=latest` cannot be combined with date bounds, and legacy
  > `since` must agree with an explicit `from`; relative windows remain exclusive
  > to `since`. Filter parameters are
  > declared FastAPI dependencies and appear in OpenAPI. The hidden `all-time`
  > alias is rejected, legacy `since` is preserved in page filters and CSV links,
  > and scope links retain the selected club. The historical CLI work is obsolete
  > because the CLI is serve-only.

  The date scope is a single open-ended start: one `<input type="date"
  name="since">` on every scoped page (`overview.html.jinja:10`,
  `trends.html.jinja:7`, `dispersion.html.jinja:10`, `shots.html.jinja:16`),
  through `_scope_params` (`pages.py:41`), `api.py:45-53` `load_shots`, down to
  `store.load_shots(scope="all|latest|since", since=...)` (`store.py:138`),
  `apply_filters` (`store.py:179`) and `_parse_since` (`store.py:163`, accepts
  `YYYY-MM-DD` or a `90d/6m/2y` window, all future-open).
  With sessions of 2–4 clubs each, users will commonly want a *bounded* window
  — "the range camp in March", "between two fittings" — to compare e.g. last
  month vs a specific past stretch; an end date is also a prerequisite for
  the period-comparison improvement views in item 6.

  Fix: add `until` (inclusive) alongside `since` across the stack:
  - `store.py`: `load_shots(scope, since, until, club)` + `apply_filters`
    (`session_date <= until`); `_parse_since`-style parsing reused for `until`.
  - Accept a window like `90d` as *ending* at today when used with `until`, or
    reject windows for `until` — decide and document.
  - `api.py:45-53` `load_shots`: read `until` query param; keep old `since`
    semantics unchanged for API back-compat.
  - `pages.py:_scope_params` + the four templates: second date input in the
    toolbar, echo value, include in CSV link (`shots.html.jinja:21`) and scope
    label ("since X → until Y").
  - CLI `--until` on `analyze`/`trends`/`dispersion` (`cli.py:77,112,...`) to
    match; same either-or checks as `--latest`.
  - Validation: reject `until < since` with a clear message; empty until =
    today's open-ended behavior.

  ### Expanded scope (verified 2026-12-04)

  Plumbing chain details found:
  - `api.py:45-55` (not 45-53) `load_shots` **implicitly overrides scope** when
    `since` is present: `scope="since" if since else scope` (`:53`) — `until`
    must trigger the same implicit-scope path (an `until` with no `since` means
    "from the beginning through `until`", which needs a new store scope or a
    combined clause; `scope="latest"` + `until` should be rejected).
  - `api.py:15` `SCOPES = ("all", "latest")`; the hidden `"all-time"` alias is
    accepted by `store.py:147,186` but rejected by api/pages — inconsistent
    scope vocabulary this change should clean up or leave explicitly alone.
  - Query params are read via raw `request.query_params` (no declared FastAPI
    params), so the auto-generated Swagger docs at `/api/docs` never list
    scope/since/club — `until` won't appear either; consider declaring params
    or documenting in README's API section.
  - `_scope_params` (`pages.py:41-46`) returns a **3-tuple consumed positionally
    at 4 routes** (overview `:70-71`, trends `:108`, shots `:125-126`,
    dispersion `:161`, often called twice per route) — adding `until` means a
    4-tuple at 8 call sites or switching to a dict; a good opportunity to
    de-duplicate the repeated calls.
  - Templates: the trends form (`trends.html.jinja:6-9`) has **no hidden `scope`
    input** (unlike overview/dispersion), so submitting `since` there silently
    drops scope — fix while touching toolbars. The shots CSV link
    (`shots.html.jinja:21`) hand-builds params in Jinja; append
    `{% if until %}&until={{ until }}{% endif %}`.
  - `store.py`: string comparison is safe — `session_date` is TEXT `YYYY-MM-DD`
    with a `idx_shots_date` index (`store.py:17,42`; `parser.py:105-106`);
    `until` = `session_date <= ?` alongside the existing `>= ?`.
  - `_parse_since` (`store.py:163-176`): its error messages hardcode `--since`
    text ("Invalid --since …"); reuse needs an `arg_name` parameter or a new
    `_parse_until`. Month/year windows are fixed 30/365-day approximations
    (`:171`), not calendar months — document whether `until` windows (if
    allowed) use the same approximation.

  CLI state found (for `--until` planning):
  - `analyze` (`cli.py:74-108`): `--scope all|latest` + `--since`; the either-or
    check exists **only here** (`:86-87`) and its message says `--latest` while
    the flag is `--scope latest` — fix wording while adding `--until`.
  - `trends` (`cli.py:111-137`): `--since` only, **no `--scope` flag** — decide
    whether `--until` alone (bounded from start) is meaningful there (it is:
    "up to this date").
  - `dispersion` (`cli.py:176-230`): `--scope` + `--since` with **no conflict
    check** — `--scope latest --since X` silently prefers since; add the same
    validation as analyze plus `--until` interaction rules (`--scope latest` +
    `--until` → error).
  - Scope label in analyze output (`cli.py:97-98`) becomes "since X → until Y"
    when both set.

  Validation rules to implement: reject `until < since` (400 in API,
  ClickException in CLI); `scope=latest` + `until` → conflict error; empty
  `until` = today's open-ended behavior; relative windows (`90d`) rejected or
  resolved-as-today for `until` (recommend: **reject** — `<input type="date">`
  can't represent them anyway, and "ending at today" makes `until=90d`
  semantically identical to no-until).

  `apply_filters` (`store.py:179-190`) is **currently dead code** — no callers
  in `src/` or `tests/` (only TODO.md references it). Decide: wire it into
  `load_shots` (single source of truth for filtering, then extend with `until`)
  or delete it. Its `elif scope == "since" or since` branch also behaves
  differently from `load_shots` on `scope=latest` + `since` (silently ignores
  since vs implicit-since) — unify if kept.

  Existing test coverage (thin):
  - `test_store.py:45-70` — scope latest, since date, `30d` window, invalid
    since. No `_parse_since`/`apply_filters` unit tests.
  - `test_api.py` — `?scope=latest`, bad-scope 400s; **no `?since=` test at all**.
  - `test_cli.py:144-166` — analyze `--scope latest`, `--since`+`--club`; the
    either-or error itself is untested.
  - Add for `until`: store-level boundary tests (inclusive `until`, `until <
    since` error, `until` alone), API 400s, CLI round-trip on all three commands,
    and a pages test that the toolbar echoes `until` and the CSV link carries it.

  Unaffected (verified): `scraper.py`/`ingest.py` have zero scope usage; the
  `/club/{name}` (`pages.py:77`) and `/report/{id}` (`pages.py:188`) routes load
  **unscoped** and bypass the toolbar entirely — out of scope but worth a
  comment noting toolbar values don't apply there.

  Touch points: `src/shotledger/store.py`, `api.py`, `web/pages.py`, the four
  toolbar templates, `cli.py`, plus `tests/test_store.py`/`test_api.py`/
  `test_cli.py`/`test_pages.py` as above.

  Structural position: **data-layer plumbing before analytics** — the Trends
  redesign's period comparisons and the chat assistant's date-scoped tools
  (item 7) both take `until`; changing the filter API after they ship means
  touching every consumer.

- [ ] **4. Redesign "Carry distance by club" so the spread and key values read at a glance**
  > 2026-12-22: **IMPLEMENTED.** `figures.distance_box()` now draws per-club lanes
  > with every finite carry, observed range, finite-count labels, Typical carry
  > from five shots, and p20–p80 bands from 20 shots. The shared finite-carry
  > summary feeds the chart, tables and API; boundary and page tests cover it.
  >
  > **2026-12-22 (second pass): the plan is well supported by published guidance.**
  > Box plots need roughly **20+ observations per group** before quartiles and
  > outlier fences mean anything (Minitab guidance via Statohub; dotplotmaker;
  > visualizing.org), and below that the recommended replacement is an
  > individual-value or jittered dot plot. Weissgerber (*Circulation* 2019) is
  > more specific and directly applicable: for small n, **emphasize the dots and
  > de-emphasize or delete the box**, jitter symmetrically, make box width
  > proportional to n, and **put n in the axis label**.
  >
  > Real data makes this decisive: pooled all-time, only 6 of 14 clubs clear n=20
  > (95, 69, 47, 45, 43, 40; the rest are 3–20). Scoped to the **latest session
  > there are just two clubs, at 8 and 7 shots.** The current box plot is
  > overinterpreting small samples nearly everywhere.
  >
  > Additions worth making:
  > - Put per-club **n in the lane label** (e.g. `7 Iron (95)`) — cheapest, clearest
  >   honesty signal.
  > - Define the small-n fallback explicitly: below a threshold, draw the min→max
  >   line and dots but **suppress the p20–p80 band** rather than computing one
  >   from 4 points. Reuse whatever threshold item 6 settles on — one app-wide policy.
  > - Scale band opacity/thickness with n rather than drawing every band identically.
  > - Pin `np.percentile`'s `method` argument explicitly so test expectations do not
  >   drift across numpy versions.

  Current viz: `figures.distance_box()` (figures.py:22-43) — a horizontal
  Plotly box (quartiles/median, outlier dots beyond the whiskers) with raw
  shots overlaid as identical blue dots on the same y line. On the overview
  page (`overview.html.jinja:36`, `pages.py:68`) and report page
  (`report.html.jinja:21`). Problems for the actual goal — seeing the spread
  plus the "good average" and short/longest:
  - Quartile box + individual shots mix two encodings in one lane; with 10–20
    shots per club the box is mostly hidden behind dots and the quartiles
    overinterpret small samples.
  - The numbers the overview table already computes — `middle_60` (typical
    carry), shortest, longest (`stats.py:25`) — are not drawn at all; the box
    median/whiskers don't correspond to them, so chart and table don't reinforce
    each other.
  - Mean is invisible (box shows median); no visual anchor for "typical";
    everything is one color so clubs blur together; order is avg-descending
    (reuses `club_sort_key` from item 1).
  - Matplotlib CLI twin `charts.py:plot_distances` (and `plot_dispersion`)
    will drift further from the web view unless updated too.

  Fix direction (value-annotated range plot per club, Trackman distance-control
  style):
  - Per club lane: **thin line min→max (total spread), thick band for the middle
    60% interval (20th–80th percentile), bold tick/line for the "typical carry"
    stat (name from item 2)**, faint shot dots jittered on the lane.
  - Direct annotation of values at the band ends (shortest / middle-60 /
    longest) instead of hover-only; one accent color per club (reuse the
    dispersion palette) so lanes separate visually.
  - Either drop the quartile box or keep it togglable; with per-session samples
    of a few clubs, percentiles of the pooled scope are the more honest spread
    summary. Compute the p20/p80 interval server-side (extend `club_stats` or a
    small helper in `stats.py`) rather than relying on Plotly box internals.
  - Keep x-axis in yd, shared across clubs; sort via the global club order.

  ### Expanded scope (verified 2026-12-04)

  Current-figure facts:
  - `distance_box` builds one box trace + one scatter trace per club, all in
    three shared blues (box `#7fb2d9`/`#cfe3f7`, dots `#1f6fb2`); layout height
    is `60 * len(clubs) + 140` (`figures.py:39`) —
    keep that sample-aware height idiom.
  - Embedding is **not** `fig.to_html()`: the figure dict goes through Jinja
    `| tojson` into an inline `<script>` and `renderFig()`
    (`base.html.jinja:57-59`, Plotly CDN 2.35.2). Everything the redesign uses
    (annotations, line traces, jittered markers) must be plain JSON — already
    the established pattern (`_ring_labels` `figures.py:269-277`, gap-band
    annotations `:410-413`).
  - Reuse for per-club lane colors: `_club_palette(n)` (`figures.py:208-213`)
    for lane accents, or `_club_hue` light/dark pair (`:216-224`) for
    band-light + tick-dark. Caveat: hue-keyed by **position in the passed
    club list**, so a club's color changes when the scoped club set changes —
    with item 3's `until` making scoped sets common, consider name-keyed
    stability later (out of scope, note it).

  Stats gap: `club_stats` (`stats.py:7-31`) returns
  `club, shots, longest, avg, middle, middle_60, shortest, avg_side, side_stdev,
  left, right` — `middle_60` is a **scalar trimmed mean**, not an interval.
  There is **no percentile/quantile helper anywhere in the repo** (grep: no
  `quantile|percentile` in src). Add e.g. `middle_60_interval(s)` → `(p20, p80)`
  in `stats.py` using `np.percentile` (numpy already imported `stats.py:3`);
  small-n rule needed: n≤4 currently trims nothing (`_trimmed_mean` k=0 edge) —
  for the band, fall back to min/max below some n and decide interpolation
  method (numpy default is linear). Column names follow item 2's decision.

  ~~CLI parity: `plot_distances` (`charts.py:10-30`)…~~ **DEAD SCOPE (verified
  2026-12-22):** `src/shotledger/charts.py` does not exist and matplotlib is not
  a dependency. The CLI is serve-only. No CLI parity work is required.

  Companion copy to update: overview caption `overview.html.jinja:34` (currently
  explains table Side/Middle 60%), the report table has **no** caption
  (`report.html.jinja:6-19`), and `_fairway_panel` copy is unrelated. Add a
  one-line legend under the new chart: "line = shortest→longest, band = middle
  60%, tick = typical carry".

  Tests: **nothing asserts on `distance_box` or `plot_distances` content today**
  — only `test_pages.py:47-54` (page contains `Plotly.newPlot`) and
  `test_cli.py:116-125` (`distances.png` exists). The redesign is safe to build;
  add new figure-structure tests: per-club traces present with expected
  x-extents (min/max), band endpoints == p20/p80 of fixture carries, annotation
  texts include longest/shortest values (fixture 4 clubs × 10 shots).
  **Corrected 2026-12-22: "~10–20 shots per club" is not the real design target.**
  The actual distribution is bimodal — all-time per-club counts run 3–95, while a
  single-session scope yields ~7–8 shots for 1–2 clubs. Design for both ends.

  Touch points: `figures.py:distance_box`, `stats.py` (percentile helper +
  interval columns), `overview.html.jinja` / `report.html.jinja` captions,
  `charts.py` CLI parity, new figure tests.

  Structural position: **depends on 1 + 2** (order + stat naming); self-contained
  otherwise, so it can land in any spare slot after those.

- [x] **5. Dispersion map: global 68% / 95% circle toggles to cut noise**
  > 2026-12-22: **DONE IN SUBSTANCE.** Fairway and landing maps have global 68%/95%
  > buttons, independent club/zone visibility, `Plotly.react` updates, and saved
  > preferences. Both map types use toggleable scatter traces. The controls are
  > buttons rather than checkboxes, 68% is the default rather than both, and
  > 95%-derived gap bands remain layout shapes and are not gated; these are minor
  > specification differences, not missing core functionality.
  >
  > **2026-12-22 (second pass): `dispersion_pattern()` has been deleted** — zero
  > references remain in `src/`. Every sub-task below about converting its
  > layout `shapes` to traces, and its five decorative legend entries, is **dead
  > scope**. Nothing further is needed here; the item can be closed outright.
  > All `figures.py:NN` references below have also drifted by ~180 lines
  > (the file is now 644 lines), and `_fairway_panel.html.jinja` is 24 lines, not 9.

  The dispersion map (`_fairway_panel.html.jinja`, rendered via
  `renderFairway()` in `base.html.jinja:60-77`, built by `fairway_dispersion()`
  in `figures.py:342-422`) overlays every club's 68% and 95% ellipse in the
  "all" tab — with a full bag that's 2N ellipses and hard to read. Current
  controls are insufficient:
  - The only toggle is Plotly's legend click, which is **per club** ("7 Iron
    95%"), not per percentage class, and there's no "hide all 95%" option.
  - The per-club (non-all) tabs are worse: the 68% circle in
    `dispersion_pattern()` (`figures.py:188-195`) is drawn as layout `shapes`,
    which Plotly legends cannot toggle — the fake legend entries
    (`figures.py:166-174`) are decorative.

  Fix: add a "Show: ☑ 68% ☑ 95%" checkbox control in `_fairway_panel.html.jinja`
  and implement it in `renderFairway()` in `base.html.jinja`:
  - In `fairway_dispersion()`, tag each `_ellipse_trace` so the client can find
    it — e.g. put `visibility` state in `legendgroup`/trace `name` (already
    "<club> 68%"/"<club> 95%") or a custom field, and set `legendgroup="68%"` /
    `"95%"` for class-wide grouping (keep club color identity via trace color).
  - On checkbox change, call `Plotly.restyle(divId, {visible: ...}, tracesMatching)`
    against the current tab's figure; state must persist across tab switches
    (re-apply after `show()` re-renders, since `renderFairway` rebuilds the plot
    per tab via `renderFig`).
  - Convert the `dispersion_pattern()` per-club σ ellipses + 95% circle from
    layout `shapes` to line traces (like `_ellipse_trace` already does — see its
    comment at figures.py:228-231) so they're toggleable there too, or scope
    this item to the fairway map only and note the shapes limitation.
  - Default both on; consider defaulting 95% off when >4 clubs are shown.
  - Also gate the gap-band shading (`_gap_bands`, figures.py:406-413) — it's
    95%-derived, so tie it to the 95% toggle or keep it always visible.

  ### Expanded scope (verified 2026-12-04)

  Trace/legendgroup state today:
  - Every circle trace's `legendgroup` **equals its name** ("<club> 68%" /
    "<club> 95%") — set inside `_ellipse_trace` (`figures.py:236`), so grouping
    is per club+class. The class-wide lever is changing that one line (shared
    helper used by both the per-club and all tabs).
  - Per-club tab: shots + `_club_scatter` + exactly 2 ellipse traces
    (`:358-379`, legend on at `:376-378`); all tab: per-club shots + circles
    loop `:386-394` + gap bands `:406-413`, legend on `:416`.
  - **Trace names are load-bearing for tests**: `test_fairway.py` `circles_of`
    (`:64-65`) matches the `68%`/`95%` **name suffix**;
    `test_single_club_tab_shows_own_68_and_95_circles` (`:93`) asserts names
    `["7 Iron 68%", "7 Iron 95%"]` exactly; `:98,:109` only assert
    `legendgroup` is *truthy*, so class-wide legendgroups still pass.
    **Constraint: do not change trace `name` format** — carry the class on a
    custom trace field instead (Plotly tolerates extra keys; read them client-
    side from `div.data`).
  - `_gap_bands` line correction: the **definition** is `figures.py:323-339`
    (the 406-413 range is the consumption loop building shapes + labels). It is
    derived from `semi_y_95` (`:329-330`). Gating it to the 95% toggle means
    hiding both the layout shapes and the gap annotations — restyle can't touch
    layout shapes, so gating requires either moving gap bands to line/fill
    traces or re-plotting with/without them on toggle (recommend: keep always
    visible for v1, revisit with the item-8 rewrite since both touch this code).
  - `dispersion_pattern()` spans `figures.py:105-197` (not just 188-195):
    `circle_95` is a `type:"circle"` **shape** (`:151-156`, added `:194`), the
    per-axis 68/95 ellipses are shapes at `:192-193`, and the 5 fake legend
    entries (`:166-174`) are `x/y:[None]` scatters that restyle cannot act on.
    Converting them is the same `_ellipse_trace` pattern; its comment
    (`:228-231`) records the verified lesson that geometry must live in x/y.

  Client-side work (`base.html.jinja`):
  - `renderFairway(divId, tabsId, fairway)` (`:60-77`): tabs are `<button>`s;
    `show(key)` → `renderFig` → **full `Plotly.newPlot` rebuild per tab**
    (`:57-59`) — restyle state is wiped on every switch, so the checkbox state
    must live in JS module scope and be re-applied at the end of `show()`
    (after `newPlot` resolves; `Plotly.newPlot` returns a promise).
  - Matching traces for restyle: iterate `div.data`, compute trace indices
    where the class tag == "68%"/"95%", then
    `Plotly.restyle(divId, {visible: bool|'legendonly'}, indices)` — Plotly
    2.35.2 (CDN, `:7`) fully supports `restyle`/`react`.
  - Where the control goes: `_fairway_panel.html.jinja` is 9 lines; insert the
    checkbox row between the tab row (`:3`) and figure div (`:4`). The panel is
    a shared include parameterized by `fig_id`/`tabs_id`, embedded at
    `overview.html.jinja:37-38` (render call `:42`) and `report.html.jinja:22-23`
    (render call `:27`) — the JS must handle two independent panel instances on
    different pages (and the per-page render call must pass checkbox wiring, so
    extend the `renderFairway` signature and both call sites, or bind the
    checkboxes by DOM convention inside the panel).
  - The panel's explanatory `<p>` (`_fairway_panel.html.jinja:5-8`) hardcodes
    "click a legend item to toggle a club" — update copy with the new controls.
  - Tabs are hidden when `fairway.tabs.length <= 2` (`:63`) — checkbox row
    should still show for a single club (per-club tab still has 68/95 traces).

  Default-95%-off-when->4-clubs: needs club count client-side (it's in
  `fairway.tabs`), so it's a one-liner in `renderFairway` init — but it changes
    what users see by default vs all existing behavior and tests that render
    pages; gate behind an explicit decision.

  Tests to touch (`test_fairway.py`, 210 lines): the name/legendgroup tests
  above must keep passing (see constraint); if gap bands get gated,
  `test_all_clubs_shows_gap_band_between_disjoint_clubs` (`:112`),
  `test_gap_band_label_states_bounds` (`:176`) and
  `test_all_clubs_no_gap_band_when_circles_overlap` (`:200`) are affected at the
  *figure-build* level only if gating moves into Python — client-side gating
  leaves them untouched (another reason for client-side v1). Add: a figure
  test that each circle trace carries the class tag field.

  Pairing warning: items 5 and 8 both edit `fairway_dispersion`/`_fairway_layout`
  and `_ellipse_trace` — see item 8; do them back-to-back, not in parallel.

  Touch points: `src/shotledger/figures.py`, `src/shotledger/web/templates/`
  `base.html.jinja`, `_fairway_panel.html.jinja`, embedding call sites in
  `overview.html.jinja:42` / `report.html.jinja:27`, `tests/test_fairway.py`;
  decide on (and maybe include) the `dispersion_pattern` shapes→traces
  conversion or explicitly scope it out.

  Structural position: **isolated UI polish** — only shares `fairway_dispersion`
  with item 1 (tabs/palette), so it slots anywhere after item 1; lowest risk of
  conflict with the Trends work (but see pairing note with item 8).

- [ ] **6. Trends redesign: improvement-focused, pooled chronological views**
  > 2026-12-22: **IMPLEMENTED as descriptive Trends.** The pooled rolling view
  > now lives on Trends with calendar dates, warm-up/missing-value gaps and
  > 30-day absence breaks. Explicit disjoint periods compare the same per-club
  > metrics with shot counts, finite counts and distinct practice dates. The
  > duplicated Dispersion time-series panels were removed after their readings
  > moved; no statistical improvement/bootstrap verdict was added.
  >
  > **2026-12-22 (second pass) — STATISTICS GATE RESOLVED: pooled shot-level only.**
  > Mann–Kendall needs a minimum of 4 points, is marginal at 5, and guidance
  > (USEPA 2009; Statistics How To; hydroblog) wants **8–10** before the result is
  > trustworthy; below n≈10 the normal approximation for Var(S) fails and exact
  > tables are required. Real per-club session counts: 7 Iron 8, Driver 8,
  > 50 Wedge 7, 5 Iron 6, 8 Iron 6, PW 6, 56 Wedge 3, **everything else 1–2**.
  > The best-covered club in the bag sits exactly at the floor and only two clubs
  > reach it. There is also a six-month gap (2026-01-14 → 2026-07-30), so the
  > series is not evenly spaced and a slope-per-session would mislead even where
  > n is adequate. Therefore:
  > - **Drop per-club-per-session Theil–Sen and Mann–Kendall from scope.** They
  >   cannot earn a verdict on 2–8 points and would manufacture false confidence.
  > - Build on the existing shot-level `rolling()`, where n is 40–95 per club.
  > - For "am I improving?", use a **numpy percentile bootstrap of
  >   first-half-vs-second-half robust σ over shots, not sessions**.
  > - **Do not add scipy.** Its only draw was `theilslopes`, now out of scope.
  > - Express the one minimum-data policy in **shot** counts, not session counts.
  > - Render the six-month gap explicitly on any calendar-time axis rather than
  >   interpolating across it.
  >
  > The item's premise is confirmed: median clubs-per-session is 2–3 (range 1–7),
  > so the per-session lines really are as sparse as described.

  (MERGES the former "Refactor the Trends page" and "Replace per-session-per-club
  charts with pooled chronological views" items — one redesign, per that note.)

  The page is weak because a session typically contains only 2–4 clubs, so the
  per-session line charts get 2–4 sparse, statistically jumpy lines each.
  Current state (`pages.py:97-110` → `trends.html.jinja`, all via
  `figures.trend_lines()` figures.py:444):
  - "Average carry per session", "Directional bias", "Dispersion size (side σ)"
    — one line per club per session off `club_history` (`stats.py:44`); clubs
    missing from a session leave holes; no normalization; no trend line or
    confidence anything moved.
  - Same flaw on the Dispersion page: per-session `lr_fig`/`fb_fig`/`bias_fig`
    (also `trend_lines`, `pages.py:148-150`, dispersion.html.jinja:148-151),
    fed by `dispersion_history()` (dispersion.py:218).
  - Meanwhile the real improvement machinery lives on the **Dispersion** page:
    "Am I improving? (summary)" (dispersion.html.jinja:107, via
    `dispersion.improvement()` dispersion.py:260 — first-half vs second-half
    robust σ + ▼/→/▲ verdicts) and the rolling-spread chart
    (`figures.rolling_spread()` figures.py:425 on `dispersion.rolling()`
    dispersion.py:228).

  What already works: rolling_spread pools shots chronologically with a rolling
  window — coverage gaps never make holes, % of carry normalizes across clubs.
  Make Trends about improvement in that pooled style and move
  "Am I improving?" into it; dispersion keeps its static-analysis tables.

  Research/design needed before building:
  - Method for calling a trend real with small samples: rolling robust σ
    (existing `rolling()`), per-club Theil–Sen regression with significance, or
    first-vs-second half with bootstrap CI (upgrade of `improvement()`) —
    using bounded periods once item 3's `until` exists. Minimum session count
    before any honest verdict.
  - Normalization across clubs: % of carry (`spread_pct`) vs z-score vs
    club-relative.
  - Layout for sparse coverage: small multiples per club (ordered via item 1)
    vs one normalized pooled chart (+ split by club *family* —
    wedges/irons/woods); improvement table with sparklines.
  - Other pooled candidates to evaluate: rolling bias/center-movement;
    calendar heat strip per session (dots, no lines between missing clubs);
    shot-level |deviation| scatter with smoothed fit; oldest-N vs newest-N
    pooled distributions.
  - What to do with carry/bias trends: secondary metric in the same small
    multiples, or drop.
  - De-duplication: Trends panels and Dispersion's per-session σ charts and
    "Am I improving?" summary converge here; dispersion page sheds both.

  ### Expanded scope (verified 2026-12-04)

  Inventory of what moves / retires:
  - **Trends page today** (`pages.py:97-110`, `trends.html.jinja` 28 lines): 3
    `trend_lines` figures from `club_history` (`avg_carry`, `avg_side`,
    `side_stdev`), gated on `not history.empty`.
  - **Dispersion page today**: σ panels (`lr_fig`/`fb_fig`/`bias_fig`,
    `pages.py:148-150` from `dispersion_history`, gated `nunique() > 1`),
    "Am I improving?" summary (`dispersion.html.jinja:107-137`, from
    `improvement()` `pages.py:159`), rolling chart panel (`:139-146`). Note
    the two different "enough data" gates (`not empty` vs `>1 session`) — the
    redesign should define one minimum-data policy.
  - **Retire/replace**: `figures.trend_lines` (`:444-462`), the three Trends
    figures, the three dispersion σ panels, and the "Am I improving?" table all
    converge into the new Trends page; `rolling_spread` (`:425-441`) extends
    rather than retires.

  Data-layer facts for the design:
  - `club_history` (`stats.py:44-57`) → `club, session_date, shots, avg_carry,
    avg_side, side_stdev`; a club absent from a session produces **no row** (not
    NaN) — holes are invisible stepped lines in `trend_lines`. Single-shot
    sessions report `side_stdev = 0.0` (misleadingly tight — the redesign should
    use `shots` to weight/flag these).
  - `dispersion_history` (`dispersion.py:218-225`) → per club+session with
    `shots, shots_used_robust, middle_side(_robust), avg_carry_yd,
    lr_sigma(_robust), fb_sigma(_robust), lr_sigma_pct, fb_sigma_pct,
    window_lo, window_hi, bias_abs`.
  - `rolling()` (`dispersion.py:228-257`) → per-shot rows
    (`center_side/carry`, `spread_yd`, `spread_pct`, `min_periods=3` warm-up
    NaNs); `rolling_spread` x-axis is **shot index, not date** — a redesign
    showing calendar time must surface `session_date` in the trace (currently
    only in hover-free index space; add customdata).
  - `improvement()` (`dispersion.py:260-283`) verdict = % change of
    `lr_sigma_robust` mean between session halves via `_verdict` (`:286-294`):
    ≤−10% "▼ improving", ≥+10% "▲ getting wider", else "→ steady", "n/a" on
    degenerate input, "need more sessions" if club has <2 sessions. Only the
    **L/R axis** gets a verdict; F/B and bias are shown without one.

  Statistics constraint: **no scipy** — `pyproject.toml` runtime deps are
  exactly `click>=8.1, fastapi>=0.165.0, jinja2>=3.1.6, pandas>=2.1,
  requests>=2.31, uvicorn>=0.55.0` (dev: `httpx>=0.29.0, pytest>=8.0`).
  **Corrected 2026-12-22: matplotlib is no longer a dependency.**
  Per the resolved gate above, the answer is the numpy bootstrap of
  first-vs-second-half robust σ (reusing `_robust_mask`); Theil–Sen and
  Mann–Kendall are out of scope, so no scipy is needed.

  Design-doc intent (`docs/plans/2026-12-02-dispersion-views-design.md`):
  cross-club/cross-time comparison normalizes σ by avg carry (% of carry) and
  uses rolling windows; the rolling normalized chart was conceived as "**the**
  single 'am I improving' view" with a first/second-half ▲/▼ summary — the
  redesign realizes that intent; dispersion page keeps static tables
  (`dispersion_stats`/aim windows) only.

  ~~CLI parity: matplotlib twins `plot_carry_trend` / `plot_dispersion_trend`…~~
  **DEAD SCOPE (verified 2026-12-22):** `src/shotledger/charts.py` does not exist
  and there is no matplotlib reference anywhere in `src/`. The CLI is serve-only.
  No CLI parity work is required for this item.

  Test coverage today (gaps matter): `rolling` —
  `test_dispersion.py:75` (length + spread_pct math); `dispersion_history` —
  `:65`; `club_history` — `test_stats.py:70`; **`improvement` and
  `trend_lines` have no direct tests** (only page-smoke text checks
  `test_pages.py:68,149`). No assertions exist on verdict strings, minimum
  sessions, or figure structure — build those alongside the redesign.

  Item-3 dependency concretely: period comparisons ("March camp vs now") need
  `until` in `load_shots_fn`; new `improvement`-style functions should take
  two explicit period frames (or `since/until` pairs), not session halves.

  Touch points: `pages.py` trends+dispersion routes, `trends.html.jinja`,
  `dispersion.html.jinja`, `figures.py` (`trend_lines` retired,
  `rolling_spread` extended, new figure funcs), `dispersion.py`
  (`improvement`, `rolling`, `dispersion_history`), possibly `pyproject.toml`
  (scipy decision), `charts.py` CLI parity, tests.

  Structural position: **biggest rebuild, depends on 1 (ordering/palette) and
  3 (`until` for period comparisons)**; do its design research early, but
  schedule the build after the plumbing items.

- [ ] **7. Data-aware chat assistant ("ask my shot data") backed by the local LLM**
  > 2026-12-22: **NOT STARTED.** There is no chat route, template, navigation entry,
  > LLM configuration, tool-calling loop, or related test coverage.
  >
  > **2026-12-22 (second pass) — the tool-calling gate is two curl calls, not a
  > build.** If the endpoint is `llama-server` (llama.cpp), per its own
  > `docs/function-calling.md`:
  > - OpenAI-style tool calling **requires the server to be started with
  >   `--jinja`**. Without it, tool calls do not work regardless of model.
  > - Tool use is advertised for "~any model": models with a native tool-call
  >   template (Llama 3.1/3.3, Hermes 2/3, Qwen 2.5, Mistral Nemo, Functionary,
  >   Command R7B, DeepSeek R1, GPT-OSS) use it; everything else falls back to a
  >   **generic path** that works but "may consume more tokens and be less
  >   efficient than a model's native format."
  > - **Parallel tool calls are off by default** — send `"parallel_tool_calls":
  >   true` — and are only supported on some models.
  > - Aggressive KV quantization (e.g. `-ctk q4_0`) "can substantially degrade
  >   the model's tool calling performance." Relevant if the shared 8189 server
  >   runs quantized KV.
  >
  > **Verification steps, before any build work:**
  > 1. `GET {LLM_BASE_URL}/props` — inspect `chat_template` /
  >    `chat_template_tool_use` to confirm the loaded template is tool-aware.
  > 2. `POST {LLM_BASE_URL}/chat/completions` with a one-function `tools` array
  >    and a question that forces a call; check for
  >    `choices[0].message.tool_calls`.
  >
  > Note `qwen3.8-flash-next` is **not** on the native-handler list, so expect the
  > generic path: budget extra prompt tokens and keep the tool count small. The
  > existing plan B (a dedicated small tool-brain, as family_chat does) stands.
  > Confirmed: `requests` is already a runtime dep and `httpx` is dev-only and
  > stripped from the image, so the hand-rolled client really is the zero-new-dep
  > choice.
  >
  > Design coupling: **do not expose per-session trend verdicts as chat tools** —
  > item 6 concluded they are not statistically supportable on this data.

  Goal: a chat panel in the web app where the user asks natural-language
  questions about their shots ("has my 7-iron tightened since August?",
  "which club gaps under 150yd?"), and the assistant queries the store and
  does the math to answer — not vibes from the model.

  Model config — mirror how ai-study-guide (Flashcard Studio) is wired in the
  corsair-ansible-setup repo (researched):
  - The app is a container that talks to the local model via a plain
    **OpenAI-compatible chat-completions endpoint**, configured only by env
    vars (roles/study_guide/templates/study-guide.container.j2:28-34):
    `LLM_BASE_URL` = `http://<host>.tail7452e.ts.net:8189/v1`
    (group_vars/all.yml:36,54 — `models_port: 8189`), `LLM_MODEL` =
    `qwen3.8-flash-next` (roles/study_guide/defaults/main.yml:37),
    `LLM_API_KEY` empty (local gufo server needs no key).
  - The endpoint is served by the `gufo` runtime container (digest-pinned
    `gufo-runtime` image, group_vars/all.yml:33), reachable over the tailnet
    via MagicDNS; note "only ONE LLM holds 8189 at a time" (all.yml:52-54) —
    shotledger shares the same port/model as study_guide, openclaw,
    family_chat, so no new serving infra is needed.
  - shotledger currently has ZERO LLM config/deps (checked pyproject.toml) —
    add a settings module reading `LLM_BASE_URL` / `LLM_MODEL` / `LLM_API_KEY`
    with the same names, so the corsair role for shotledger can inject them
    exactly like study_guide's container template does.
  - Shotledger is already deployed on the same host (README.md /
    corsair README:242 lists `shotledger` alongside `study-guide`), so the
    tailnet URL pattern applies as-is.

  Implementation sketch (FastAPI app in `web/`):
  - `POST /chat` (or `/ask`) with question + short history; render a chat
    panel template like the other pages; stream tokens if easy, batch is fine.
  - **Grounded answers via tool-calling**: expose shotledger's existing
    functions as tools the model can call — `club_stats`, `dispersion_stats`,
    `aim_zone`, `club_history`, `dispersion_history`, `load_shots` with
    scope/since/until/club filters (store.py already does all the math).
    Loop: model picks tool(s) → run pandas locally → feed results back → final
    answer, so every number traces to computed data.
  - System prompt with a compact data dictionary (columns from columns.py,
    club list, session date range) so the model uses real column/club names —
    frozen only after items 1–3 settle names, order, and filter params.
  - Guardrails: read-only tools only, cap result rows sent back to the model,
    show which tools ran under the answer, degrade gracefully with a clear
    error when 8189 is down or another LLM holds the port.
  - Decide client: hand-rolled `requests` against `/chat/completions` (matches
    study_guide's minimal-dependency style) vs `openai` SDK (new dep).
  - Note: the big Qwen on 8189 is a chat model; family_chat uses a separate
    small tool-calling "chat brain" (`Qwen3.5-4B`, all.yml:42-43) — if tool
    calling misbehaves on the big model, that pattern (dedicated small
    tool-brain) is the fallback.

  ### Expanded scope (verified 2026-12-04, this repo only — corsair claims
  above are from the external repo and unverifiable here)

  Baseline confirmed: zero LLM references outside TODO.md; runtime deps exactly
  `click, fastapi>=0.165.0, jinja2>=3.1.6, matplotlib>=3.8, pandas>=2.1,
  requests>=2.31, uvicorn>=0.55.0` (dev: `httpx`, `pytest`). **`requests` is
  already a runtime dep; `httpx` is dev-only and gets stripped from the image**
  (`Dockerfile` installs `--no-dev --inexact`) — so the hand-rolled
  `requests` client is the zero-new-dep choice, and any new lib must go into
  runtime deps or it disappears in the container. `requires-python >=3.11`
  (Docker runtime 3.12).

  Integration points (found):
  - App factory: `api.create_app(data_dir, ingest_fn=None)` (`api.py:22`)
    defines routes inline, stashes config on `app.state` (`:39-40`), then calls
    `register_pages(app, store, load_shots)` (`:119-120`). Mirror that shape:
    new `chat.py` with `register_chat(app, store_fn, load_shots_fn)` called
    from `create_app`, with an injectable `llm_client`/`chat_fn` seam — the
    same DI pattern as `ingest_fn` that makes tests mockable today.
  - POST pattern to copy: JSON bodies, not forms — `POST /api/reports`
    (`api.py:102-113`, Pydantic `ScrapeRequest` model, `_check_origin` CSRF
    guard `api.py:136-142`, errors as `HTTPException(400)`/`detail`) and
    `POST /prefs` (`pages.py:173-184`, `await request.json()` + `_check_origin`).
    Client side: `scrape.html.jinja:26-38` `fetch` + render `body.detail` on
    error. `/chat` must call `_check_origin` identically.
  - `load_shots_fn(request)` already returns a scoped DataFrame — but it does
    **not** parse `club`/`until` for tool use; chat tools should call
    `store.load_shots(scope, since, until, club)` directly (after item 3).
  - Settings: follow `config.py`'s plain-`os.environ` idiom (module-level env
    name constants, read-at-call-time, explicit-override resolver, `None` on
    blank — `config.py` is 27 lines), but with the **unprefixed** names
    `LLM_BASE_URL`/`LLM_MODEL`/`LLM_API_KEY` to match study_guide; resolve once
    into `app.state` like `archive_dir` does. Document in the README env table
    (`README.md:86-100`, "everything is env or flag, no config file").
  - Nav: flat anchors in `base.html.jinja:45-52` — add
    `<a href="/chat" class="{{ 'active' if active == 'chat' }}">Chat</a>` after
    Dispersion; template context sets `"active": "chat"`.
  - Data dictionary for the system prompt: `columns.py` `ALL_COLUMNS` is
    `(key, label)` pairs — `LABELS` dict (`:47`) + `TEXT_COLUMNS` (`:55`)
    cover names/units/categorical-vs-numeric but **not semantics** (e.g. side
    − = left); combine with `dispersion.GLOSSARY` (`dispersion.py:14-77`) for
    definitions. Also inject live facts: distinct club list (item 1 order),
    session date range, per-club shot counts.
  - Tool wrappers (all take a DataFrame; `jsonable()`/`_records()`
    `api.py:125-133` already make DataFrames JSON-safe for feeding results
    back):
    - `club_stats(shots)` → per-club distance table (`stats.py:7`)
    - `dispersion_stats(shots)` → per-club raw+robust σ (`dispersion.py:127`)
    - `aim_zone(shots)` → ellipse/circle guidance (`dispersion.py:136`)
    - `club_history(shots)` / `dispersion_history(shots)` → per club+session
    - `load_shots(scope, since, until, club)` → raw filtered rows (`store.py:138`)
    Plus a `list_sessions()` helper (dates + clubs + shot counts) — the model
    will need it to resolve "since August" into a date.
  - Row cap: enforce in the tool-runner (truncate + tell the model it was
    truncated) before results go back into the prompt.
  - Streaming: **none exists today** (all fetches are non-streaming JSON) —
    token streaming needs `StreamingResponse` + a fetch ReadableStream/SSE
    client; recommend batch-first (`stream: false` on `/chat/completions`),
    streaming as a follow-up.
  - Deployment: compose runs on the default bridge network (no
    `network_mode`/custom `networks`), host port loopback-only
    (`127.0.0.1:8321:8321`), config via plain `environment:` map — outbound
    HTTP from the container reaches the tailnet MagicDNS URL fine, but
    `localhost` LLM_BASE_URL would **not** work; env injection is a 3-line add
    mirroring the existing `SHOTLEDGER_*` entries. Health/degradation: probe
    the endpoint lazily (don't fail app boot when the LLM is down), surface a
    user-visible error + the failing URL when a request fails (8189 held by
    another model = connection refused or unexpected-model errors).
  - Test plan: reuse `test_pages.py` fixtures (`empty_client`/`loaded_client`
    via `create_app(ingest_fn=…)` + TestClient) with a monkeypatched
    `llm_client` returning scripted tool-call turns (mirror `make_ok_post`,
    `test_pages.py:12`); CSRF test mirrors `test_api.py:67`; env-var tests
    mirror `test_serve_env.py`. Data-backed assertions use the
    `sample_report`/`REPORT_ID` fixtures.

  Risks / unknowns to timebox: quality of tool-calling on the big Qwen (test
  early with 3–5 canned questions; fallback = family_chat's small dedicated
  tool-brain pattern); whether 8189's server exposes a real `/v1/tools`
  surface (verify against the gufo endpoint before building the loop);
  conversation-state storage (recommend: none — client holds history, stateless
  server, consistent with the app's zero-DB-for-state posture).

  Touch points: new `chat.py` (+ settings), `api.py`/`web/pages.py` routes,
  new template + base.html nav, `pyproject.toml` (only if not hand-rolling),
  `docker-compose.yml` env block, tests with a mocked LLM endpoint; later a
  corsair role env block mirroring study_guide's.

  Structural position: **last — a consumer of everything**: tools should be
  built on final stat names (item 2), bag-ordered clubs (item 1), and the
  since/until filter API (item 3); improvement questions also get better
  answers once the item 6 trend machinery exists.

- [x] **8. Dispersion map: taller corridor proposal closed; equal-scale alternative accepted**
  > 2026-12-22: **OPEN ONLY IF THE ORIGINAL DESIGN IS STILL WANTED.** The old
  > square view, `X_HALF`, and fixed 520px fairway layout no longer exist. The
  > current map is rotated so carry runs horizontally and side vertically;
  > `_scaled_view()` preserves equal px/yd scaling and caps the side window at
  > fairway plus `SIDE_PAD_YD`. Tests explicitly enforce that behavior. This is a
  > different design from the proposed tall corridor with decoupled side bounds,
  > so either record it as an accepted alternative and close this item, or specify
  > the remaining desired layout before changing it.
  >
  > **2026-12-22 (second pass): recommend closing as "accepted alternative."**
  > This is a pure product preference between two coherent designs and no research
  > will settle it. Equal-scale is the more honest default — it does not distort
  > the relationship between side miss and carry — and the tests already enforce
  > it. Leaving the item open will not resolve anything; reopen only if a specific
  > read turns out to be hard on the current map.

  The fairway dispersion map (`fairway_dispersion()` figures.py:342, framed by
  `_square_view()` figures.py:296 and `_fairway_layout()` figures.py:280) forces a
  **square yd/unit view** (`min_side = 2 * X_HALF = 60` yd, x range derived as
  `[x_lo, x_lo + (top - y_bottom)]` to keep y span == x span so the 68%/95%
  overlays read round). Two symptoms, one root cause:
  - **Cramped top-to-bottom**: with the square lock the map can never be taller
    than it is wide, so the 100→200 yd bag (and tee→driver beyond it) is squashed
    into a short panel — the vertical distance gapping is what the all-clubs
    coverage view is *for*, and it's the part that looks most cramped.
  - **~50 yd of dead rough on each side**: the same square inflates the side (x)
    window toward the full 60 yd minimum even though real shots only reach a
    handful of yards left/right — width the user never needs, at the cost of height.

  Fix (corridor, not square — the design doc `2026-12-02-overview-fairway-dispersion-design.md:50`
  actually specified "no equal-aspect … corridor intentionally compressed"; the
  implementation drifted to square to keep circles round):
  - **Dynamic side window**: replace the fixed `X_HALF`/`min_side` framing with a
    side range = furthest-left/right drawn shot (or 95% circle edge, whichever is
    wider) **plus ~5 yd padding** on each side, still keeping the centerline
    (x=0) inside the view. Drop `X_HALF`/`min_side` entirely.
  - **Longer map**: decouple y span from x span. Give the view a taller plot
    (height driven off the carry span, e.g. a px-per-yard scale with a floor and
    a cap so it grows with the bag's carry range) instead of `height: 520` fixed.
  - Trade-off to note: dropping equal-aspect means the 68%/95% overlays stop
    reading as perfect circles (they become ellipses matching real per-axis σ,
    which is arguably more honest). If circles-must-stay-round is desired,
    instead keep `scaleanchor` but cap the square at the side data (so it can't
    reach 60 yd) — pick one and document it.

  ### Expanded scope (verified 2026-12-04)

  **Historical status (2026-12-04): not implemented.** The current-code status is
  in the item's 2026-12-22 note above; the square-layout details below are kept
  only as historical research and must not be applied to current `figures.py`.

  How the square lock actually works (localized, no Plotly aspect config):
  - `_square_view()` (`figures.py:296-302`) computes a single `half` from
    `max(x-half, y-half, min_side/2) × 1.1` and returns
    `(x_mid - half, bottom, bottom + 2*half)` — arithmetic, not Plotly
    `scaleanchor`/`aspectmode` (none exist in the fairway code; `scaleanchor`
    appears only in `dispersion_pattern:182`).
  - `_fairway_layout()` (`:280-293`) fixes `"height": 520` (`:282`) and derives
    the x range **from the y span** (`"range": [x_lo, x_lo + (top - y_bottom)]`,
    `:286`). Decoupling = changing these two spots + the bound math feeding
    them.
  - `X_HALF = 30` (`:201`) is used **only** as the `min_side=2*X_HALF=60`
    default in `_square_view` — deleting it touches one signature + 2 call
    sites. `FAIRWAY_HALF = 12.5` (`:200`, the 25 yd fairway itself) is separate
    and stays.
  - Bound math ≈ 18 lines total: per-club box (`:361-365`, union of shot
    min/max with that club's 95% ellipse edges via `semi_x_95`/`semi_y_95`) and
    all-club box (`:396-404`, union across every club's 95% edges). Both feed
    `_square_view`.

  Coverage-metric nuance: the fairway bounds use **per-axis** `semi_x/y_95`
  while the existing coverage test measures with **wider-axis** `radius_95`
  (`test_fairway.py:132-135`) — they coincide on the fixture (side σ small) but
  diverge on real bags (F/B σ usually ≫ side σ). The rewrite must decide which
  metric defines "circle edge" and keep tests consistent with it.

  Tests to rewrite (all three assert exact `y-span == x-span`):
  - `test_all_view_covers_every_club_circle_and_stays_square` (`:121-137`) →
    assert y-span > x-span, coverage of every club's 95% edge, side window =
    data extent + padding.
  - `test_y_axis_zoomed_to_cluster_so_circles_stay_round` (`:140-159`) →
    corridor assertions per club + all.
  - `test_all_view_stays_square_for_extreme_carry_spread` (`:162-173`, Driver
    250 vs 50 Wedge 100) → the key regression fixture for the taller corridor:
    x window must stay near the data (~±10 yd + pad), y spans ~100→250+, and
    clip-policy behavior (currently "y may clip extremes but never rescale")
    needs an explicit decision for the corridor.

  Geometry decisions to lock in the design pass:
  - px-per-yard: pick floor/cap, e.g. `height = clamp(y_span * px_per_yd, 520,
    ~900)`; per-club tabs (small carry span) and the all-tab (full bag) share
    `_fairway_layout`, so the scale applies to both — verify single-club views
    don't become absurdly tall or shrink below today's 520.
  - x window: max(|furthest shot side|, |95% ellipse edge|) + 5 yd, floor at
    the fairway width (25 yd + padding so the drawn fairway/rough rects never
    overflow the plot), centerline x=0 always inside.
  - Round-vs-ellipse trade-off: recommend the honest per-axis ellipse (design
    doc's intent) and update `_fairway_panel.html.jinja:5-8` copy ("68% (dark)
    / 95% (light) dispersion ellipses" already says ellipses — verify after
    change).
  - Design doc corroboration (`:50`): "no equal-aspect (a 25 yd × 100+ yd
    corridor is intentionally compressed horizontally, as Trackman does)".

  Interaction with item 5 (pair these): item 5 keys toggles off trace names/
  class tags on the same circle traces; item 8 changes the ranges those traces
  render into and rewrites the same `_fairway_layout` + bound math; if 95%
  gets client-gated (item 5) the side-window math (item 8) can keep sizing to
  95% edges regardless of visibility (sizing stable, display toggled — state
  that explicitly). Do 5 and 8 back-to-back on one branch.

  Non-findings (checked, no action): `_fairway_layout_shapes` (`:243-266`)
  draws fairway rect, rough rects, centerline, and 25-yd rings — the design
  doc's "tee marker at origin" was never built and is **not** part of this
  item; "tee→driver beyond it" in the item text refers only to y-span extent.

  Touch points: `figures.py` (`X_HALF`, `_square_view`, `_fairway_layout`,
  `fairway_dispersion` both bound-math blocks); rewrite the three squareness
  assertions in `tests/test_fairway.py` to assert a data-derived side window
  (extent + padding) and a taller-than-wide corridor; panel copy check in
  `_fairway_panel.html.jinja`.

  Structural position: **isolated UI polish, same surface as item 5** — both edit
  `fairway_dispersion`/`_fairway_layout`, so do them together or back-to-back to
  avoid churn; only shares the club-ordering/palette dependency with item 1.

## Planned features

- [x] **10. Well-struck iron gapping analysis** — implemented as the contact-first
  personal strike profile in `gapping.py`, `/api/gapping`, and `/gapping`.
  The historical criteria below are retained for research context; the current
  contract at the top of this file and in the design document governs behavior.
  Personal remembered-shot recall validation remains a follow-up because the
  archive has no such labels.
  > Historical description: isolate shots that meet the
  > owner's strike, club-speed and smash-factor criteria, then show the carry
  > gapping those shots actually produce. This was a **new, separate analysis
  > view**, not another series, column or overlay in the existing graphs/tables.
  > 2026-12-22: **IMPLEMENTED under the current contact-first contract.** Owner decisions: use a
  > ±5 mm centre-face tolerance in both directions, and include the 50° wedge
  > alongside the 5-iron through PW. The 50° wedge still needs an estimated
  > club-speed range before it can qualify shots; do not invent one from the
  > other clubs. All supplied T250 lofts and solid-amateur smash-factor ranges
  > are recorded below so the rules are explicit and testable.
  >
  > ⚠️ **2026-12-22 (second pass): THESE CRITERIA FAIL ON THE REAL DATA AND MUST
  > NOT BE IMPLEMENTED AS WRITTEN.** Applied to `data/shotledger.db` they yield
  > **7 qualifying shots in total, across 2 of 7 clubs** — the chart and the
  > adjacent-gap table (which need both sides of a gap) would render empty.
  > The 50° wedge speed gate is also **resolved**: the database already holds 45
  > measured 50-Wedge club speeds, so nothing needs to be asked or invented.
  > See "Revised criteria" below and §1 of
  > [`docs/plans/2026-12-22-roadmap-deep-analysis.md`](docs/plans/2026-12-22-roadmap-deep-analysis.md).
  > The tables further down are retained as the *original specification* and as
  > an optional strict "reference criteria" mode — not as the default.
  >
  > **Full step-by-step product/technical design:**
  > [`docs/plans/2026-12-22-well-struck-gapping-design.md`](docs/plans/2026-12-22-well-struck-gapping-design.md).
  > Settled display choices: dedicated Gapping page; mean qualifying carry as the
  > primary statistic with median/range context; full-bag summaries and gaps with
  > the selected club highlighted rather than filtered out. The detailed design
  > covers page layout, qualification, API semantics, chart/gap table, shot
  > drill-down, empty/provisional states, implementation steps, and acceptance tests.

  ### Revised criteria (2026-12-22 second pass) — use these, not the tables below

  Measured yield of the original criteria, stage by stage:

  | Club | Total | After ±5 mm | After speed | After smash |
  |---|---|---|---|---|
  | 5 Iron | 45 | 5 | **0** | 0 |
  | 6 Iron | 13 | 2 | **0** | 0 |
  | 7 Iron | 95 | 20 | 10 | 5 |
  | 8 Iron | 43 | 9 | 4 | **0** |
  | 9 Iron | 14 | 4 | 3 | **0** |
  | Pitching Wedge | 40 | 8 | 2 | **0** |
  | 50 Wedge | 47 | 7 | 7 | 2 |

  Three independent causes:

  1. **±5 mm is a sweet-spot filter, not a well-struck filter.** It is a square
     two-sided window on both axes and keeps 18.8% of shots (15.3% on a radius).
     That matches the published expectation exactly — Andrew Rice's TrackMan
     research reports single-digit handicaps find the sweet spot "less than 20%
     of the time" — so the filter is working as designed; it is just the wrong
     tool for a carry-averaging feature.
  2. **The estimated club-speed windows do not match observed speeds.** The 6-iron
     (spec 81–84, observed p25–p75 80.4–81.1) and 8-iron (spec 77–81, observed
     72.8–76.6) overlap almost not at all.
  3. **The smash windows sit below this player's actual means**, because the T250
     lofts are strong. Observed club mean is at or above the top of the spec
     window for the 5-iron (1.404 vs 1.34–1.40), 6-iron (1.400 vs 1.31–1.37) and
     9-iron (1.306 vs 1.24–1.30) — the filter discards the *best* strikes.

  **Use a radial strike tolerance with sourced tiers**, not a ±mm square box.
  All published definitions are radial; a box also ranks strikes incoherently (a
  7 mm-high/7 mm-toe strike is 9.9 mm out but passes ±8 mm, while a more centred
  9 mm-toe/0 mm-high strike fails). Item 9 already plans
  `mean(sqrt(offset² + height²))`, so radial keeps the two features consistent.
  Horizontal dispersion here runs ~1.5× vertical (offset SD 7.3–10.8 mm vs height
  SD 4.2–8.5 mm), so a symmetric square penalises heel/toe unfairly; if a
  non-radial window is ever wanted it should be an ellipse.

  | Tier | Radius | Keeps (this data) | Basis |
  |---|---|---|---|
  | Sweet spot | 5 mm | 15% | Rice (TrackMan): single digits <20% of the time |
  | Well struck | 10 mm | 45% | ~this player's median radial miss (10.7 mm) |
  | **Clean contact (default)** | **16 mm** | **75%** | NHSJS 2026 published 7-iron cutoff |

  The 16 mm default has direct published backing: a 2026 NHSJS launch-monitor
  study (single experienced golfer, ~100 mph driver, TrackMan, 331 seven-iron
  shots — closely matching this owner's profile) defined its well-struck subset as
  "within 16 mm of the club face center for the seven-iron," retaining **78%** of
  shots. This database at 16 mm retains **74.9%** overall and **89.2%** of
  seven-irons — near-identical, confirming the striking is normal and the filter
  was the problem.
  <https://nhsjs.com/2026/structural-differences-in-commercial-golf-balls-and-their-effect-on-launch-monitor-performance-with-a-driver-and-seven-iron>

  **Replace the static speed/smash tables with per-club percentile windows**
  computed from the scoped data, so the feature self-calibrates instead of
  rotting as the swing changes. Tested recipe (±8 mm strike, speed ≥ club p25,
  smash ≥ club median) — every club qualifies and the result is actionable:

  | Club | Qualifying | Well-struck carry | All-shot carry | Gap to next |
  |---|---|---|---|---|
  | 5 Iron | 6 | 180.2 | 153.5 | 5.3 |
  | 6 Iron | 4 | 174.9 | 166.8 | 14.3 |
  | 7 Iron | 25 | 160.6 | 148.8 | 14.6 |
  | 8 Iron | 12 | 146.0 | 134.0 | 5.0 |
  | 9 Iron | 6 | 141.0 | 137.3 | 12.9 |
  | PW | 6 | 128.1 | 121.7 | 18.4 |
  | 50 Wedge | 8 | 109.7 | 96.9 | — |

  That surfaces the real finding: **5i/6i overlap (5 yd), 8i/9i overlap (5 yd),
  and PW→50° is an 18-yard chasm.** Show the resolved per-club thresholds in the
  UI so they stay inspectable, and show the sample count at each strike tier —
  watching the gaps move as the tier tightens is itself the useful feedback.

  **50° wedge gate: CLOSED.** 45 measured 50-Wedge club speeds exist (median 73.3,
  p25–p75 65.9–75.0, range 56.5–78.3). No owner input and no extrapolation needed.
  Web research confirms no external source would have helped: published swing-speed
  charts stop at the pitching wedge, and this player's PW sits at ~75% of their
  98.5 mph driver median versus the ~83% a generic mid-handicap chart predicts, so
  a borrowed number would have been wrong.

  **Required regression test:** assert the default recipe yields non-empty
  per-club results on the sample fixture. The original spec would have passed
  every unit test and still shipped a blank page.

  ### Research findings that constrain the design

  - TrackMan defines **Impact Height** as vertical distance above/below the
    centre of the club face and **Impact Offset** as horizontal heel/toe distance
    from that centre. Smash Factor is ball speed / club speed and measures energy
    transfer; it is affected by impact location, dynamic loft and other factors,
    so it must not be treated as a stand-alone strike-location measurement.
    Sources: TrackMan Help Center, *Impact Height (Tee to Green)*,
    *Impact Offset (Tee to Green)* and *Smash Factor (Tee to Green)*:
    https://support.trackmangolf.com/hc/en-us/articles/39724519074843-Parameters-Impact-Height-Tee-to-Green
    https://support.trackmangolf.com/hc/en-us/articles/39724554752155-Parameters-Impact-Offset-Tee-to-Green
    https://support.trackmangolf.com/hc/en-us/articles/39726314021915-Parameters-Smash-Factor-Tee-to-Green
  - ShotLedger already stores the required fields: `club`, `carry_yd`,
    `club_speed_mph`, `smash_factor`, `impact_height`, `impact_offset`.
    `parser.py` preserves TrackMan's impact values in **metres**; the existing
    display layer multiplies them by 1000 for millimetres. The new filter must
    compare `abs(impact_height) <= 0.005` and
    `abs(impact_offset) <= 0.005` in stored units, never compare millimetres to
    the raw values. Missing values must not qualify as zero/centred strikes.
  - Gapping guidance supports averaging repeatable, well-struck shots and
    looking at adjacent-carry gaps; it does not support turning one average into
    a precise loft bend recommendation. FlightScope recommends at least five
    solid shots per club and removing mishits; its gapping guide likewise uses
    small gapping sessions and average carry. Treat this feature as evidence for
    a fitting discussion, not an automatic “bend X degrees” diagnosis.
    Sources: https://flightscope.com/blogs/blogs/club-gapping-with-mevo-getting-started
    and https://www.hirekogolf.com/blog/post/guide-to-gapping-your-irons-correctly-solving-iron-distance-gaps
  - Carry (not total distance) is the appropriate comparison because roll and
    ground conditions affect total distance. Existing hidden-shot tombstones and
    all current `scope`/date filtering must apply before qualification, so hidden
    shots cannot reappear in this analysis. The selected `club` is a display
    highlight for the full-bag gapping view, not a SQL exact-club restriction.

  ### Feature checklist

  - [ ] **Dedicated page and navigation:** add `/gapping` and a Gapping navigation
    link after Dispersion, with a short explanation that this
    isolates qualifying shots and does not alter the existing overview,
    dispersion, trends, club or shot tables/charts.
  - [ ] **Reusable qualification rules:** put the club criteria in a small
    pure-Python module (for example `gapping.py`) rather than scattering them
    through Jinja or route code. Return both qualifying shots and per-club
    summaries so the page and JSON API use exactly the same calculation.
  - [ ] ~~**Centre-face strike filter:** ±5 mm on both axes.~~ **SUPERSEDED** —
    use the radial tiers in "Revised criteria" above (default 16 mm radius; 5 mm
    remains available as the "sweet spot" tier). Missing strike data is still
    excluded and the metres→mm conversion still must be documented.
  - [ ] ~~**Club-speed filter:** fixed per-club ranges.~~ **SUPERSEDED** — derive
    per-club windows from the scoped data (speed ≥ club p25). The table below is
    retained as the original specification / optional strict mode only:

    | Club | Estimated club speed (mph) |
    | --- | --- |
    | 5-iron | 83–86 |
    | 6-iron | 81–84 |
    | 7-iron | 79–83 |
    | 8-iron | 77–81 |
    | 9-iron | 75–79 |
    | PW | 73–77 |

    Club names must normalize to TrackMan's `5 Iron` … `9 Iron`,
    `Pitching Wedge`/`PW`, and `50 Wedge` forms without accidentally including
    other wedges or clubs.
  - [ ] ~~**Smash-factor filter:** fixed solid-amateur ranges.~~ **SUPERSEDED** —
    these sit below the player's observed means for the 5i/6i/9i and reject their
    best strikes. Use smash ≥ that club's median within scope. Table retained as
    the original specification / optional strict mode only:

    | Club | T250 loft | Solid amateur smash factor |
    | --- | --- | --- |
    | 5-iron | 24° | 1.34–1.40 |
    | 6-iron | 27° | 1.31–1.37 |
    | 7-iron | 30.5° | 1.30–1.36 |
    | 8-iron | 34.5° | 1.28–1.33 |
    | 9-iron | 38.5° | 1.24–1.30 |
    | PW | 43° | 1.18–1.25 |
    | 50° wedge | 50° | 1.12–1.20 |

    Missing club speed, smash factor, carry or either impact measurement excludes
    that shot from the qualifying set; retain the total-shot count so the user
    can see how selective the filter is.
  - [x] ~~**Resolve the 50° wedge speed input.**~~ **CLOSED 2026-12-22** — the
    database holds 45 measured 50-Wedge club speeds (median 73.3, p25–p75
    65.9–75.0). Under data-derived windows this resolves itself; no owner input
    and no extrapolation required.
  - [ ] **Well-struck carry summary:** for each supported club show total shots,
    qualifying shots, **mean qualifying carry** as the primary statistic, median
    and qualifying carry range as context. Keep a minimum-sample policy
    visible—at least five qualifying shots is a useful review threshold, while
    smaller samples remain visible as provisional rather than disappearing.
  - [ ] **Adjacent-club gapping:** calculate signed and absolute gaps between
    consecutive qualifying carry estimates in bag order (5 → 6 → 7 → 8 → 9 → PW
    → 50° wedge), only when both clubs have usable qualifying data. Label gaps
    as provisional when either side has fewer than five qualifying shots; do not
    compare across an unsupported/missing club as though it were a direct gap.
  - [ ] **Comparison without changing existing visuals:** on the new page only,
    optionally show each club's all-shot carry average beside its qualifying
    carry average to explain why the filtered result differs. Do not add this
    series/column to existing graphs or tables.
  - [ ] **Scope, club highlight, and shot drill-down:** support the existing
    all/latest/date filters, preserve them in links, and keep the full bag for
    summaries/gaps while highlighting the selected club and its qualifying shots.
    Provide a compact list to inspect individual qualifying shots. Reuse the
    existing shot-detail/hide flow rather than creating a second shot-editing system.
  - [ ] **JSON endpoint and OpenAPI:** expose the same qualification/summary
    result under a dedicated endpoint (for example `/api/gapping`) with the
    shared filters documented. Keep existing `/api/stats`, `/api/shots`, and
    dispersion response shapes unchanged.
  - [ ] **Tests:** cover inclusive speed/smash boundaries, ±5 mm boundaries in
    stored metres, missing/NaN values, club-name aliases, hidden shots, scoped
    data, small samples, missing adjacent clubs, gap signs/order, and page/API
    smoke tests. Use synthetic shot frames for exact boundary tests plus the
    existing sample-report fixture for integration tests.
  - [ ] **Documentation:** add the new page and endpoint to README/OpenAPI
    documentation, including the criteria, units, provisional-sample warning,
    and the fact that these are observations for loft fitting—not automatic
    loft-change prescriptions.

  ### Integration touch points

  - New pure calculation module: `src/shotledger/gapping.py` (or a focused
    addition to `stats.py` if kept very small).
  - API: `src/shotledger/api.py`, reusing `load_shots_data` / `ShotFilters`.
  - Page: `src/shotledger/web/pages.py`, a new Jinja template, and the nav in
    `web/templates/base.html.jinja`.
  - Existing data needs **no schema migration or re-scrape**: the required shot
    fields already exist in `parser.py` / `store.py`.
  - Tests: new `tests/test_gapping.py` plus focused additions to
    `tests/test_api.py` and `tests/test_pages.py`.

  Structural position: **independent of the existing chart redesigns**; it can
  be implemented after the shared filtering/statistics foundations without
  changing items 4, 6, 7 or 8. The only product input still needed before a
  complete 50° wedge implementation is its estimated club-speed range.

- [ ] **9. Club-face impact-location heatmap**
  > 2026-12-22 implementation update: the raw-dot release is implemented with
  > `/impact`, `/api/impact`, exact counts, summaries, orientation metadata and a
  > semantic shot list. **No density/KDE heatmap ships.** No browser or browser
  > automation runtime was available and the npm registry was blocked, so the
  > required browser and interactive accessibility checks could not be performed.
  > Wheel contents and static assets from an isolated installed wheel were
  > verified successfully. Complete those browser/accessibility gates before
  > adding density.
  >
  > Original research: **RESEARCH AND DESIGN COMPLETE.** Implement as a
  > dedicated **Impact** page using the existing scoped shot query. No SQLite
  > schema change, re-scrape, Python plotting dependency, or new JavaScript package
  > is required. The agreed design is: original generic club-face SVG artwork,
  > a custom Canvas renderer, a Gaussian kernel-density heatmap clipped to the
  > face, and optional raw-shot points.
  >
  > **2026-12-22 (second pass) — design holds up; two corrections:**
  > - ✅ **PACKAGING GATE CLOSED — no `pyproject.toml` change needed.** Per the
  >   Hatch build docs, `packages = ["src/shotledger"]` is "semantically
  >   equivalent to `only-include`" and selection is **directory/pattern based,
  >   not Python-file based**, so every file under that directory ships, `.js`
  >   and `.svg` included. `artifacts` is only required for gitignored or
  >   build-generated files. Checked: this `pyproject.toml` has no `exclude`,
  >   `include`, `only-packages`, or `skip-excluded-dirs` rules, and `.gitignore`
  >   matches nothing resembling `.js`/`.svg`. The Jinja templates already ship
  >   to the container by exactly this mechanism — that is the existing proof.
  >   Keep the wheel-inspection smoke test as cheap confirmation; it should pass
  >   first time. The mount-before-catch-all ordering requirement still stands.
  > - ✅ **The 2–8 mm bandwidth clamp is validated.** Silverman bandwidths computed
  >   on the real data land between 1.34 and 5.66 mm across all 14 clubs. The 8 mm
  >   maximum never binds; the 2 mm minimum binds only twice, on n=3 and n=14
  >   samples — exactly the degenerate case it was designed for.
  > - ⚠️ **The 40-shot fixture is not representative of missing data.** The design
  >   notes both impact fields are present for every fixture shot, but the real
  >   database is missing impact data on **27 of 425 shots (6.4%)**, concentrated
  >   in the 8 Iron (8), PW (6), 50 Wedge (4) and Driver (4). The planned
  >   missing-value tests therefore cannot rely on the fixture — add synthetic
  >   null/NaN rows or they will not exercise that path.
  > - ℹ️ `handedness` is `'Right'` for all 425 shots, and there is **no putter and
  >   no unknown club** in the data. The putter/unknown "face unavailable" state
  >   and any left-handed handling are untestable against real data — cover them
  >   with synthetic rows or scope them out of v1 explicitly.
  > - ℹ️ If item 10's thresholds change (they have), decide deliberately whether
  >   this item's n≥5 heatmap threshold stays linked to item 10's sample rule or
  >   becomes independent.

  ### Goal and user flow — research settled

  Show where shots struck the club face, pooled over any existing scope:

  - All sessions or latest session.
  - Inclusive `from` / `to` dates, `since`, and existing relative presets.
  - One club at a time, ordered with `sort_clubs()` / `club_sort_key()`.
  - Generic face family: driver, fairway wood/hybrid, or iron/wedge.

  TrackMan Performance Studio's own Impact Location view shows **actual impact
  points for selected individual shots and a heatmap for entire shot groups**
  (<https://www.youtube.com/watch?v=PdYGQ2jIHdk>, transcript around 06:09).
  Mirror that useful two-mode behaviour:

  - **Density mode (default for a group):** smoothed relative-density heatmap.
  - **Shots mode:** individual impact points, optionally over a faint heatmap.
  - A three-state control is clearer than two unrelated toggles:
    `Heatmap`, `Heatmap + shots`, `Shots only`.
  - For fewer than two valid points, force `Shots only` and explain why KDE is
    unavailable. For a large group, default to heatmap to avoid overplotting.

  The page should include the shared scope toolbar, club selector, face map,
  colour legend, concise strike summary, and a semantic shot list. Empty scopes
  and scopes without usable impact measurements need explicit empty states rather
  than a blank map.

  Route and navigation:

  - `GET /impact` for the server-rendered page.
  - `GET /api/impact` for the same prepared payload, using the existing
    `ShotFilters` dependency so it appears in OpenAPI.
  - Add **Impact** to `base.html.jinja`, preferably after **Dispersion**.
  - Reuse `_scope_params()`, `_date_params()`, and `_scope_toolbar.html.jinja`.
  - Preserve `scope`, `from`, `to`, `since`, and `club` in links and filter forms.
  - Do not change response shapes of existing APIs.

  A panel on Dispersion is a later alternative, not part of v1. Keeping the first
  version on its own page avoids crowding the existing dispersion visualizations.

  ### End-to-end implementation sequence

  Build and verify in this order so each layer is testable before the next:

  1. **Prepare data:** add pure `impact.py` functions for validation, unit
     conversion, family selection, points, summary, and JSON-safe payloads.
  2. **Test calculations:** cover missing values, signs, small samples, constant
     coordinates, summaries, and family mapping before writing UI code.
  3. **Add page/API plumbing:** register `/impact` and `/api/impact` with the
     existing filter dependency; verify empty, scoped, reversed-date, and hidden-
     shot behaviour.
  4. **Add static assets:** create original face paths and the Canvas renderer;
     mount `/static` with FastAPI `StaticFiles` before the catch-all report route.
  5. **Verify packaging:** build the wheel and container; confirm JS/SVG files are
     present and `/static/...` returns 200 from the installed package.
  6. **Render the face:** draw outline, centre crosshair, direction labels, and
     responsive high-DPI canvas before adding density.
  7. **Add density and points:** calculate the KDE grid, clip it to the face path,
     then draw points and the relative-density legend.
  8. **Add interaction and accessibility:** mode control, pointer hit-testing,
     shot details, semantic shot list, resize behaviour, and loading/error states.
  9. **Document and smoke-test:** README page/API/filter/units notes, browser
     checks for every face family, and full pytest plus container verification.

  ### Data findings — no migration needed

  `parser.SHOT_COLUMNS`, the `shots` table, and existing databases already contain:

  | Field | TrackMan meaning | Stored unit | Heatmap unit |
  |---|---|---|---|
  | `impact_offset` | Horizontal position relative to face centre | metres | millimetres |
  | `impact_height` | Vertical position relative to face centre | metres | millimetres |

  Convert with `value * 1000`; do not run the yard/mile-style distance conversion
  used for carry and side. The existing display rules in `columns.py` and
  `base.html.jinja` already use this `1000` multiplier.

  Coordinate convention to preserve and label:

  - Positive `impact_offset` → toe; negative → heel.
  - Positive `impact_height` → top/high; negative → bottom/low.
  - `(0, 0)` is TrackMan's calculated face centre.

  TrackMan sources:

  - <https://support.trackmangolf.com/hc/en-us/articles/39724519074843-Parameters-Impact-Height-Tee-to-Green>
  - <https://support.trackmangolf.com/hc/en-us/articles/39724554752155-Parameters-Impact-Offset-Tee-to-Green>
  - <https://doi.org/10.58445/rars.4237> explicitly describes positive offset as
    toe and positive height as top for TrackMan 4 data.

  The raw fixture also has a `Stroke.ImpactLocation` object with the same values;
  the current parser reads `Measurement.ImpactHeight` and `Measurement.ImpactOffset`.
  Keep the current measurement fields for consistency and do not add a second data
  source. In the 40-shot fixture both fields are present for every shot; observed
  ranges are approximately −21.39…12.84 mm high and −19.89…19.89 mm offset.

  Filtering and visibility already come from `Store.load_shots()`:

  - `session_date` and club filters are applied in SQL.
  - Hidden shots are deleted from `shots` and protected by tombstones, so they
    cannot leak into this feature.
  - Rebuild-from-raw automatically retains both impact fields.
  - Old databases already have both columns; no new `_SCHEMA` column is needed.

  **Filter semantic to preserve:** latest scope currently means the latest session
  in the whole database, then the club predicate is applied. Do not silently change
  this to “latest session in which the selected club appears” as part of item 9.
  If that behaviour is wanted later, specify and test it as a separate filter change.

  ### Renderer decision and implementation

  Use a small browser-side **Canvas 2D renderer**, not a rectangular Plotly heatmap
  over an image:

  - Plotly 2.35.2 is already present, but a heatmap trace cannot easily be clipped
    to an arbitrary club-face outline. A rectangular density layer would imply
    impacts outside the physical face and look misleading.
  - Canvas supports `save()`, the face `Path2D`, `clip()`, drawing, and `restore()`.
    This provides the required arbitrary clipping without another dependency.
  - Browser reference: <https://developer.mozilla.org/en-US/docs/Web/API/CanvasRenderingContext2D/clip>
  - Composite alternative if needed:
    `globalCompositeOperation = "destination-in"`;
    <https://developer.mozilla.org/en-US/docs/Web/API/CanvasRenderingContext2D/globalCompositeOperation>

  Modules and assets:

  - `src/shotledger/impact.py`: pure Python preparation of valid millimetre points,
    summary statistics, family selection, and JSON-safe payload shared by page/API.
  - `src/shotledger/web/static/impact.js`: density-grid calculation and Canvas draw;
    no frontend build step or new JavaScript dependency.
  - `src/shotledger/web/static/club-faces.js` or a JSON/path module: original path
    data for generic driver, fairway wood/hybrid, and iron/wedge outlines. Keeping
    path data in JS avoids async SVG loading and lets the same `Path2D` string be
    used for drawing and clipping. A separate SVG file is only needed if a visual
    preview/export requires standalone artwork.
  - `src/shotledger/web/templates/impact.html.jinja`: controls, map, legend, summary,
    shot list, and empty states.
  - `src/shotledger/web/pages.py`: `/impact` route using `load_shots_fn(request)`.
  - `src/shotledger/api.py`: `/api/impact` using the existing `ShotFilters`.
  - `src/shotledger/web/templates/base.html.jinja`: navigation and shared styling.

  **Static serving is not currently implemented.** `web/` has templates and mirror
  code but no static directory or `/static` mount. Add, in `create_app()` before
  the root `/{report_id}` catch-all:

  ```python
  from pathlib import Path
  from fastapi.staticfiles import StaticFiles

  static_dir = Path(__file__).parent / "web" / "static"
  app.mount("/static", StaticFiles(directory=static_dir), name="static")
  ```

  FastAPI's documented mount pattern:
  <https://fastapi.tiangolo.com/tutorial/static-files/>. Reference the assets as
  `/static/impact.js` and `/static/club-faces.js`; do not use filesystem paths in
  browser URLs. Keep all assets same-origin so rendering/export does not taint the
  canvas or require a remote network request.

  ~~**Packaging must be tested, not assumed.** …add the minimal wheel
  `artifacts`/`include` rule needed for `web/static`…~~
  **CORRECTED 2026-12-22 — no build-config change is needed.** Re-reading the
  Hatch docs (<https://hatch.pypa.io/latest/config/build.html>), `packages` is
  directory-based, not Python-file-based: everything under `src/shotledger`
  ships, including `.js` and `.svg`. `artifacts` is only for gitignored or
  build-generated files, and nothing here is either. The settings that *would*
  drop assets — `only-packages = true`, `skip-excluded-dirs = true` — are not
  set. Just create `web/static/` and use it. Still worth running the wheel
  inspection and container smoke test once as confirmation.

  ### Face artwork and coordinate mapping

  Create simple original vector outlines; do not copy brand-specific artwork or
  depend on remote image URLs. The artwork is schematic, not a claim about the
  user's actual club model.

  Use one shared millimetre coordinate system for outline, density, points, and
  crosshair:

  - Canvas/SVG x increases from heel to toe.
  - Canvas/SVG y increases downward, so convert height with `y = centre_y - height_mm`.
  - Keep x/y scales equal so distances and density blobs are not distorted.
  - Mark face centre at `(0, 0)` with a subtle crosshair.
  - Label heel/toe and low/high directly on or around the face.
  - Include a short note: “Schematic face; positions are relative to TrackMan's
    calculated face centre.”

  Reuse `clubs.py` family classification rather than relying only on
  `club_category`, which is an unnormalised TrackMan string. Expose the private
  `_loft_and_family()` result through a small public `club_family()` helper rather
  than duplicating regex rules in `impact.py`. Wedges should use the iron/wedge
  outline; putters and unknown clubs get an explicit “face view unavailable” state
  in v1. Do not silently show an iron face for an unknown club or putter.

  **Viewing convention:** use a simple face-on diagram with **heel on the left and
  toe on the right for a right-handed player**, matching the usual left-to-right
  swing/impact diagrams. Map positive TrackMan offset (toe) to increasing screen x;
  negative offset (heel) to decreasing screen x. Keep high at the top and low at
  the bottom. Label both directions in words and state “face-on schematic” in the
  caption. Do not claim a golfer-facing or ball-facing perspective unless that
  orientation is separately verified against TrackMan's own display. Left-handed
  data keeps the same TrackMan toe/heel signs; any mirrored golfer-facing view is
  a later explicit option, not part of v1.

  Real fitting products may allow club width/height calibration because generic
  artwork cannot reproduce every head. That is a later enhancement; v1 must label
  the outline as schematic and must not claim millimetre-perfect face boundaries.

  ### Density calculation

  Calculate a two-dimensional Gaussian kernel-density estimate (KDE), not merely a
  count of coloured dots:

  - Input: valid `(offset_mm, height_mm)` pairs only.
  - Exclude rows where either coordinate is null, NaN, infinite, or non-numeric.
    Keep the shot in the overall filtered count and report how many were excluded.
  - Use an axis-aligned bivariate normal kernel on a fixed grid covering the face.
  - Start with Silverman's normal-reference bandwidth per axis:
    `0.9 * min(sample_sd, IQR / 1.349) * n**(-1/5)`.
  - v1 defaults: 2 mm minimum bandwidth, 8 mm maximum bandwidth, and a grid of
    roughly 1 mm cells (final grid resolution may be adapted to canvas size).
    Clamp the calculated bandwidth to that range so identical points do not create
    a spike and tiny spreads do not create an enormous smear. Document these as
    display defaults, not statistically optimal tuning for every bag.
  - **Small-sample policy:** `n = 1` shows only the point. `n = 2…4` shows raw
    points plus a provisional KDE labelled “few shots”; `n >= 5` enables the normal
    heatmap default. This mirrors the existing gapping research's useful five-shot
    review threshold without treating five shots as statistically definitive.
    Users can still choose `Heatmap + shots` for two to four points.
  - **Colour scale:** v1 uses per-selection relative density, normalized to the
    current grid maximum, with a sequential light-to-dark blue legend labelled
    “Lower density → higher density (relative to this view)”. It is not a probability,
    percentage, or cross-filter absolute count. If absolute comparison across date
    ranges becomes a requirement, add a separate fixed-scale control later rather
    than silently changing the v1 legend.
  - Clip the rendered density to the face path. Points outside the schematic face
    boundary must remain visible or be counted in an “outside schematic bounds”
    note rather than silently disappearing.

  KDE reference: <https://statsmodels.org/devel/generated/statsmodels.nonparametric.bandwidths.bw_silverman.html>
  (formula reference only; do **not** add statsmodels). NumPy/pandas are already
  available for preparation if useful, but the browser renderer can also evaluate
  the small grid with plain JavaScript. No SciPy dependency is needed.

  ### Canvas rendering pipeline and presentation details

  1. Measure the canvas CSS box and use `ResizeObserver` to redraw on layout changes.
  2. Scale the backing store by `window.devicePixelRatio || 1`, then scale the
     context by the same ratio so drawing remains in CSS pixels and looks sharp on
     high-DPI screens (<https://developer.mozilla.org/en-US/docs/Web/API/Window/devicePixelRatio>).
  3. Compute one equal-x/y scale and centre the schematic face; do not independently
     stretch x and y to fill the panel.
  4. Draw the face base and outline. Build `new Path2D(facePathString)` and use
     `ctx.save(); ctx.clip(facePath); ...; ctx.restore()` for density.
  5. Evaluate the Gaussian density on an offscreen low-resolution canvas/grid.
     Colour each cell by `density / maxDensity`, then scale it onto the main canvas
     with `imageSmoothingEnabled = true` for a continuous heatmap
     (<https://developer.mozilla.org/en-US/docs/Web/API/CanvasRenderingContext2D/imageSmoothingEnabled>).
     Keep the numeric KDE calculation separate from browser interpolation so tests
     do not depend on Canvas smoothing behaviour.
  6. Restore the unclipped context before drawing the outline, centre crosshair,
     direction labels, and optional raw points. Raw points outside the schematic
     boundary remain visible in a padded margin and are counted in the payload.
  7. Use a sequential blue palette (not red/green), a visible legend, direct
     heel/toe/high/low labels, and high-contrast outlines. Do not rely on colour
     alone: the summary and semantic shot list provide the numeric alternative.
     Accessibility guidance:
     <https://designsystem.gov.scot/guidance/maps/using-colour-in-maps> and
     <https://accessibility.arizona.edu/documents-media/data-visualizations>.

  v1 controls:

  - Three-state mode: `Heatmap`, `Heatmap + shots`, `Shots only`, with the
    small-sample behaviour above.
  - Automatic bandwidth; no smoothing slider in v1.
  - Relative-density legend with low/high ends and current scale behaviour stated.
  - Optional PNG export is **not required for v1**. The chosen renderer can support
    it later with `canvas.toBlob()` without another dependency, but export needs its
    own filename/caption and accessibility review
    (<https://developer.mozilla.org/en-US/docs/Web/API/HTMLCanvasElement/toBlob>).

  ### Summary and states

  Show at least:

  - Filtered shot count.
  - Usable impact-point count and excluded-impact count when different.
  - Included session count and actual date range.
  - Mean offset and mean height in mm, labelled toe/heel and high/low directionally.
  - Standard deviation of offset and height in mm.
  - Mean radial distance from face centre in mm, calculated as
    `mean(sqrt(offset_mm**2 + height_mm**2))`.

  Handle these cases explicitly:

  1. No shots match the filters: reuse the app's helpful empty-state pattern.
  2. Shots exist but no valid impact pair: explain that impact data is unavailable.
  3. One valid point: show the point and summary; no KDE.
  4. Very small samples: show raw points and avoid presenting a smooth density as
     a reliable estimate.
  5. Unknown/putter club without an agreed outline: show a clear unsupported-face
     state rather than substituting the wrong club shape.

  ### Page composition and interactions

  Suggested desktop layout, collapsing to one column on narrow screens:

  1. Page title “Club-face impact” and one-sentence explanation.
  2. Shared all/latest/date toolbar plus a club `<select>` in canonical bag order.
  3. Summary cards: shots, usable impact points, sessions, mean radial miss (mm).
  4. Main panel with mode buttons, responsive face canvas, and relative-density
     legend. Put heel/toe and high/low labels around the face, not only in a table.
  5. Strike summary table: mean offset/height, their sample standard deviations,
     mean radial distance, valid/excluded counts, and actual included date range.
  6. “Shots in this view” semantic table/list with date, time, offset, height, and
     carry. Each row links to `/report/<report_id>` or calls the existing
     `openShotPanel(shot_id, report_id)` flow. This list is the keyboard and
     screen-reader alternative to the visual canvas; do not create hundreds of
     invisible focusable canvas proxies for v1.
  7. Caption explaining relative density, schematic geometry, face-on orientation,
     units, and the distinction between TrackMan face centre and a generic outline.

  Interaction behaviour:

  - Changing club or scope reloads the page with preserved query parameters; the
    page and `/api/impact` then use exactly the same prepared payload.
  - Pointer hit-testing uses the same mm-to-canvas transform as drawing. A point
    click opens the existing shot sidebar; nearby points use a deterministic
    nearest-point threshold rather than arbitrary DOM overlays.
  - The canvas itself is visual (`aria-hidden="true"`); the semantic shot list is
    keyboard accessible. If canvas keyboard navigation is added later, use a
    roving focus model and visible focus ring rather than making the bitmap alone
    interactive.
  - Mode changes redraw locally without refetching. Club/scope changes fetch or
    reload fresh data. Show loading and request-error states without leaving a
    stale club's heatmap visible under a new selection.
  - Payload points should carry `shot_id`, `report_id`, `session_date`, `shot_time`,
    `club`, `handedness`, `offset_mm`, `height_mm`, and `carry_yd`; cap or paginate
    the semantic list for very large scopes while keeping aggregate counts exact.
  - Suggested payload envelope: `{club, clubs, family, face_available, mode_default,
    points, summary, counts, date_range, bandwidth_mm, color_scale}`. All numeric
    values must be finite or `null`; never emit NaN/Infinity into Jinja JSON.

  ### Tests and acceptance criteria

  Add `tests/test_impact.py` for pure preparation/statistics and extend
  `tests/test_pages.py` for routing and filter behaviour. Use existing
  `sample_report`, `loaded_client`, and `Store` fixtures where practical.

  Required tests:

  - Metres to millimetres conversion and `(0, 0)` centre.
  - Positive offset = toe and positive height = high; Canvas y inversion is tested
    at the payload/renderer boundary where practical.
  - Null, NaN, infinite, and non-numeric impact pairs are excluded without dropping
    the rest of the shot row.
  - Empty input, one point, two points, zero spread, and constant coordinates do
    not produce NaN/Inf payload values or a division-by-zero bandwidth.
  - KDE grid is deterministic, finite, non-negative, and has a defined colour
    normalization when all densities are zero.
  - Family selection for driver, wood, hybrid, iron, wedge, putter, and unknown.
  - Mean radial distance uses both axes.
  - `/impact` returns 200 for an empty database and for the loaded fixture.
  - `scope=latest`, `club`, `from`, `to`, and legacy `since` reach the same filtered
    data as the other scoped pages.
  - Reversed date ranges return 400, matching existing pages.
  - Hidden shots do not appear in impact points or summary counts.
  - Club order follows `sort_clubs()`.
  - Page includes the Impact navigation link and the renderer runs after its
    definition (avoid the existing inline-script ordering regression pattern).
  - JSON embedded in Jinja remains JSON-safe and cannot emit NaN/Infinity tokens.
  - `/api/impact` returns the same counts/points as the page payload and documents
    all shared filters in OpenAPI.
  - `/static/impact.js` and the face-path asset return 200 from the app factory;
    static mounting occurs before the `/{report_id}` catch-all.
  - Wheel inspection and a container smoke test prove static assets are packaged;
    a source-only TestClient pass is not sufficient.
  - One-, two-, four-, and five-point mode defaults follow the stated policy;
    zero-density and identical-point grids never divide by zero.
  - Right-handed heel-left/toe-right and high-top/low-bottom transforms are exact;
    stored values are not mutated by display transforms.
  - Points outside the schematic outline are counted and remain inspectable.
  - The semantic shot list contains report/shot identifiers and remains usable
    without pointer interaction; canvas has a text alternative.

  Browser smoke checks during implementation:

  - Driver, wood/hybrid, and iron/wedge faces render at desktop and narrow widths.
  - Density is clipped to each outline and axes remain undistorted.
  - Changing club/date/scope redraws the map and summary together.
  - Raw points, missing-data states, colour legend, and face labels remain legible.
  - No network asset is required after the app and static files are loaded.
  - Resize the window and test high-DPI rendering; the face and points stay aligned.
  - Keyboard through every filter, mode, and shot-list action; screen-reader output
    includes the summary and shot details rather than only “canvas”.
  - Test a large all-time scope for reasonable render time and a capped/paginated
    shot list without truncating aggregate counts.

  ### Sources for rendering research

  - Canvas clipping:
    <https://developer.mozilla.org/en-US/docs/Web/API/CanvasRenderingContext2D/clip>
  - SVG clipping alternative:
    <https://developer.mozilla.org/en-US/docs/Web/SVG/Reference/Element/clipPath>
  - KDE/bandwidth formula:
    <https://statsmodels.org/devel/generated/statsmodels.nonparametric.bandwidths.bw_silverman.html>
  - Plotly.js 2.35.2 remains the current chart renderer, but is not the recommended
    renderer for this arbitrarily shaped overlay.
  - TrackMan's individual-point vs group-heatmap behaviour:
    <https://www.youtube.com/watch?v=PdYGQ2jIHdk>
  - FastAPI static mounts: <https://fastapi.tiangolo.com/tutorial/static-files/>
  - High-DPI Canvas:
    <https://developer.mozilla.org/en-US/docs/Web/API/Window/devicePixelRatio>
  - SVG path data in Canvas `Path2D` and smoothing:
    <https://html.spec.whatwg.org/multipage/canvas.html>
  - Hatchling package-data rules:
    <https://hatch.pypa.io/latest/config/build.html>

  ### Touch points

  `src/shotledger/impact.py` (new), `src/shotledger/api.py`,
  `src/shotledger/web/pages.py`, `src/shotledger/web/templates/impact.html.jinja`
  (new), `src/shotledger/web/templates/base.html.jinja`,
  `src/shotledger/web/static/` (new renderer and face assets), `pyproject.toml`
  (only the required Hatchling package-data rule), `README.md`,
  `tests/test_impact.py` (new), `tests/test_api.py`, and `tests/test_pages.py`.
  No changes should be needed in `parser.py`, `store.py`, `columns.py`, or the
  SQLite schema for v1.

  Structural position: **independent of items 4, 6, 7, 8, and 10**. Reuse completed
  items 1 and 3. It can be scheduled after item 4 or as a standalone feature; do
  not couple it to the Trends/chat work, the dispersion-map layout decision, or
  the well-struck gapping analysis.

## Nice to have

- **Name-keyed club colors.** `_club_palette`/`_club_hue` key off the club's
  *position* in the scoped club list, so a club's color changes when filters
  change the club set (more common after item 3). Derive hue from
  `club_sort_key`'s numeric key instead of list position for stable identity.
- **Chat conversation history** persisted server-side (item 7 ships stateless;
  only add if multi-device recall is actually wanted).
- **Streaming chat tokens** (SSE/ReadableStream) — follow-up to item 7's batch
  answers.
- **Calendar heat strip per session** — listed as an item 6 candidate; worth
  prototyping as its own small view if the small-multiples layout lands well.

---

## Historical execution order (second pass; superseded)

0. **Paperwork first — no code, removes two gates and real scope.**
   Close item 8 as an accepted alternative; close item 9's packaging gate; delete
   the dead CLI-parity scope from items 4 and 6 and the dead `dispersion_pattern`
   scope from item 5.
1. **Implement item 4** — percentile intervals and the annotated carry-range
   visualization, plus per-club `n` in lane labels and the small-n band-suppression
   rule.
2. **Implement item 10, re-specified** — promoted from last. Its blocking gate is
   gone, it is independent of everything else, and with the revised criteria it
   produces a real finding (the 5i/6i and 8i/9i overlaps, the 18-yard PW→50° gap).
   **Needs owner sign-off on the self-calibrating criteria before building.**
3. **Implement item 6, narrowed** — pooled shot-level only; no scipy, no
   per-session trend verdicts.
4. **Implement item 9** — club-face impact heatmap. Unchanged apart from the
   closed packaging gate and the fixture caveats.
5. **Implement item 7** — still last, but run the two-curl `--jinja` tool-calling
   check early and cheaply so the fallback decision is known before the build.

## Historical status snapshot (second pass; superseded)

**Done:** items 1, 2, 3, and 5; the Middle 60 terminology work; bounded date
filters and validation; OpenAPI filter documentation; regression tests; and the
isolated 120-shot sample database.

**Left:** item 4 (carry-distance visualization), item 6 (Trends redesign, now
narrowed to pooled shot-level), item 7 (data-aware chat), the item 8 design
decision (recommend: close as accepted), item 9 (club-face impact heatmap;
packaging gate closed), and item 10 (well-struck gapping; **criteria re-specified
2026-12-22 — the original filter returns 7 shots on real data**; the 50° wedge
gate is closed, but the new criteria need owner sign-off). Nice-to-have work
remaining is
name-keyed club colors, chat history/streaming (after item 7), and a calendar heat
strip (after item 6). Full pytest and live-server verification are still pending
because this sandbox lacks the runtime dependencies.

The remaining nice-to-have items can be scheduled independently, except chat
history/streaming, which depend on item 7.

Decision gates (updated 2026-12-22, second pass):

- ✅ **Item 6 — RESOLVED.** numpy-only; pooled shot-level bootstrap; no scipy; no
  per-session trend tests. Minimum-data policy expressed in shot counts.
- ✅ **Item 9 packaging — RESOLVED.** No `pyproject.toml` change needed; `packages`
  already ships non-Python files. Browser rendering still needs a real check.
- ✅ **Item 10 50° wedge speed — RESOLVED.** 45 measured speeds already in the
  database; no owner input needed.
- ✅ **Item 8 — DECIDED: closed as accepted alternative.** Equal-scale rotated
  map stands; a pure product preference no research can settle.
- ✅ **Item 5 — DECIDED: closed outright.** `dispersion_pattern()` no longer
  exists, so the remaining sub-scope is unbuildable.
- ✅ **Item 10 criteria — DECIDED: adopt radial tiers + data-derived windows**
  (16 mm default; 10 mm / 5 mm tightening; fixed tables kept as an optional
  strict "reference criteria" mode). Reversible, reasoning recorded in the
  analysis doc. Flag at implementation review if the owner disagrees.
- ✅ **Shared minimum-sample policy — DECIDED** (see below). Replaces the four
  separate rules in items 4, 6, 9 and 10.
- ✅ **`/tmp` sample database — DECIDED: commit a generator as a test fixture.**
  A deliverable that evaporates on reboot is not one.
- 🔲 **Item 7 — the only gate still genuinely open, and it is cheap:** run the
  `/props` + one-tool `/chat/completions` check against the live endpoint and
  confirm the server runs with `--jinja`. Needs the running endpoint, so it
  cannot be settled from the repo.

### The one minimum-sample policy (decided 2026-12-22)

Expressed in **shots**, never sessions — session counts are too small here to
carry a statistic.

| Shots | Label | Behaviour |
|---|---|---|
| n < 5 | **insufficient** | raw values/points only; no band, interval, density or verdict |
| 5 ≤ n < 20 | **provisional** | show the statistic, marked provisional, with n visible |
| n ≥ 20 | **established** | show normally, with n visible |

Both thresholds are grounded. **5** is where this codebase's own 20% trimming
first removes anything (`k = floor(5 × 0.2) = 1`) and matches FlightScope's
"at least five solid shots per club" gapping guidance. **20** is the
box-plot/quartile threshold from the visualization literature (Minitab via
Statohub; Weissgerber 2019) — exactly the question item 4 asks.

Related sharp edge: `_robust_mask` cannot exclude anything below **n = 10**, so
"robust" equals "raw" for 75% of club+session rows today. Defensible, but it
should be surfaced in the UI rather than implied away by the word "robust".

### Audit hygiene

Every `file.py:NN` reference in this document is stale. Measured drift:
`figures.py` ~+180 lines (now 644), `store.load_shots` claimed :138 / actual :319,
`dispersion.*` ~+9 to +15, `api.create_app` :22 → :29, nav block
`base.html.jinja` :45-52 → :65-72, README env table :86-100 → ~:112-117,
`config.py` "27 lines" → 77, `_fairway_panel.html.jinja` "9 lines" → 24,
`test_fairway.py` "210 lines" → 383. Symbols that no longer exist at all:
`charts.py` (whole module), `dispersion_pattern()`, `X_HALF`, matplotlib.
Prefer grepping for symbol names over trusting any line number here.
