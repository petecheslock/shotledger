# TODO

Things to fix later. Add entries with `- [ ]`, check off when done.

Items are listed **in planned execution order** (structural dependencies first).
Execution order with reasoning at the bottom.

> 2026-12-22: statuses below were audited against the current code. The detailed
> notes underneath each item are historical research; where they disagree with
> the status note, **the status note and current code take precedence**.
>
> **Current status:** items 1, 2, and 3 are done; item 5 is done in substance;
> items 4, 6, and 7 are not implemented. Item 8 remains open only
> if the originally proposed tall vertical corridor is still wanted—the current
> implementation instead uses a rotated horizontal map with equal axis scaling.
>
> Key global notes:
> - All figures are hand-built **JSON dicts** rendered by Plotly **2.35.2 from
>   CDN**. Anything emitted must be JSON-serializable; there is no plotly Python
>   package and no `scipy`.
> - Storage is **SQLite only**. `session_date` is TEXT `YYYY-MM-DD`, so ISO string
>   comparisons are safe.
> - The CLI is now serve-only; historical references to `analyze`, `trends`, and
>   `dispersion` CLI commands do not describe the current interface.

## Bugs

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
  > 2026-12-22: **NOT IMPLEMENTED.** `figures.distance_box()` is still the original
  > box plot plus raw-shot overlay. There are no percentile helpers, p20/p80
  > interval fields, range/band/tick encoding, direct value annotations, or direct
  > figure-structure tests. Item 2's terminology should be settled first.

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

  CLI parity: `plot_distances` (`charts.py:10-30`) is the same box+strip in
  matplotlib (fixed jitter seed `rng(42)`), called from `analyze`
  (`cli.py:106`). Precedent check: when the fairway map landed, the matplotlib
  dispersion twin was **not** updated and drifted badly — so full parity is
  optional, but a cheap upgrade here is replacing the matplotlib boxplot with
  the same min→max line + p20–p80 band (`ax.hlines` ×2 + `scatter`), keeping
  `_clubs_by_avg` → bag order from item 1.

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
  texts include longest/shortest values (fixture 4 clubs × 10 shots, ~10–20
  shots per club is the real design target).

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
  > 2026-12-22: **NOT IMPLEMENTED.** Trends still renders three sparse per-session
  > `trend_lines()` charts. Dispersion still contains its per-session σ/bias panels
  > and first-half/second-half improvement summary. The pooled rolling-spread chart
  > exists there too, but uses chronological shot index rather than dates; bounded
  > period comparisons and bootstrap/significance analysis have not been added.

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
  exactly `click>=8.1, fastapi>=0.165.0, jinja2>=3.1.6, matplotlib>=3.8,
  pandas>=2.1, requests>=2.31, uvicorn>=0.55.0` (dev: `httpx>=0.29.0,
  pytest>=8.0`). Theil–Sen/Mann–Kendall/bootstrap need either a scipy dep, a
  hand-rolled numpy implementation, or the bootstrap-theil-sen via existing
  numpy (`scipy.stats.theilslopes` has no numpy equivalent). Decide explicitly;
  a numpy bootstrap of first-vs-second-half robust σ is the cheapest honest
  upgrade and reuses `_robust_mask`.

  Design-doc intent (`docs/plans/2026-12-02-dispersion-views-design.md`):
  cross-club/cross-time comparison normalizes σ by avg carry (% of carry) and
  uses rolling windows; the rolling normalized chart was conceived as "**the**
  single 'am I improving' view" with a first/second-half ▲/▼ summary — the
  redesign realizes that intent; dispersion page keeps static tables
  (`dispersion_stats`/aim windows) only.

  CLI parity: matplotlib twins `plot_carry_trend` (`charts.py:62`) and
  `plot_dispersion_trend` (`charts.py:80`, two stacked panels: bias with
  `axhline(0)` + side stdev) share the sparse-line flaw; `_history()`
  (`charts.py:103`) already emits a placeholder under 2 sessions. There is no
  CLI twin for `rolling_spread`/`improvement`. Plan: retire or redirect both to
  the new pooled figure (or add a new `trends` PNG writer for pooled views).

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

- [ ] **8. Dispersion map: taller corridor + dynamic side window (it reads cramped)**
  > 2026-12-22: **OPEN ONLY IF THE ORIGINAL DESIGN IS STILL WANTED.** The old
  > square view, `X_HALF`, and fixed 520px fairway layout no longer exist. The
  > current map is rotated so carry runs horizontally and side vertically;
  > `_scaled_view()` preserves equal px/yd scaling and caps the side window at
  > fairway plus `SIDE_PAD_YD`. Tests explicitly enforce that behavior. This is a
  > different design from the proposed tall corridor with decoupled side bounds,
  > so either record it as an accepted alternative and close this item, or specify
  > the remaining desired layout before changing it.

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

## Current execution order (audited 2026-12-22)

1. **Implement item 4** — add percentile intervals and the annotated carry-range
   visualization using the settled Middle 60 terminology.
2. **Decide item 8** — either accept the current rotated equal-scale map and close
   the item, or specify the desired vertical corridor before changing the figure.
3. **Implement item 6** — build the pooled, improvement-focused Trends page.
4. **Implement item 7** — add the data-grounded chat assistant last, using the
   settled statistics, filters, and trend machinery.

Items 1, 2, 3, and 5 are complete. The remaining nice-to-have items can be scheduled
independently, except chat history/streaming, which depend on item 7.

Decision gates still to settle:
- Item 6: numpy-only statistics vs a new scipy dependency, and one consistent
  minimum-data policy.
- Item 7: verify the local endpoint's tool-calling support before building the loop.
- Item 8: accept the current equal-scale horizontal design or specify the original
  decoupled vertical-corridor behavior.
