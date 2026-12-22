# Roadmap deep analysis — 2026-12-22

Historical audit of the private archive. For current priorities, see the
[implementation review](2026-12-22-implementation-review.md). In particular,
the yield table in §1 used an 8 mm **box**, not the proposed 16 mm radius;
§2's individual-shot bootstrap and §7f's shared confidence threshold are superseded.

Review of the open TODO.md items (4, 6, 7, 8, 9, 10) against external research and
against the actual contents of `data/shotledger.db` (425 shots, 20 sessions,
2025-10-17 → 2026-12-18).

Headline: **two items are specified against assumptions the real data contradicts
(10, 6), two decision gates can be closed now at no cost (9, 7), and one chunk of
scope in items 4 and 6 is dead code that no longer exists.**

Context7 was unavailable during this research (invalid API key), so library facts
below come from official documentation fetched directly, not from Context7.

---

## 0. Stale scope: `charts.py` / matplotlib no longer exist

Items 4 and 6 both carry a "CLI parity" workstream describing
`charts.py:plot_distances`, `plot_carry_trend`, `plot_dispersion_trend`, and
`_history()`, and item 6 quotes `matplotlib>=3.8` as a runtime dependency.

Verified today:

- `src/shotledger/charts.py` does not exist.
- There is no `matplotlib` reference anywhere in `src/`.
- `pyproject.toml` runtime deps are now exactly `click, fastapi>=0.165.0,
  jinja2>=3.1.6, pandas>=2.1, requests>=2.31, uvicorn>=0.55.0`.

**Action:** delete the CLI-parity paragraphs from items 4 and 6, and correct item
6's dependency list. This removes real work from both items. Item 6's "no scipy"
constraint still holds, but it should be restated against the current dep list.

---

## 1. Item 10 (well-struck gapping) — the specified filter returns 7 shots

This is the most important finding. The criteria recorded in TODO.md were applied
to the live database. Yield per stage:

| Club | Total | After ±5 mm strike | After speed window | After smash window |
|---|---|---|---|---|
| 5 Iron | 45 | 5 | **0** | 0 |
| 6 Iron | 13 | 2 | **0** | 0 |
| 7 Iron | 95 | 20 | 10 | 5 |
| 8 Iron | 43 | 9 | 4 | **0** |
| 9 Iron | 14 | 4 | 3 | **0** |
| Pitching Wedge | 40 | 8 | 2 | **0** |
| 50 Wedge | 47 | 7 | 7 | 2 |

**Total qualifying shots in the entire database: 7, across 2 of 7 clubs.** Neither
club clears the spec's own five-shot "useful review threshold" with margin (7-iron
is exactly 5; the 50° wedge has 2). The gapping chart and the adjacent-gap table —
which require *both* sides of a gap to have data — would render completely empty.
Building item 10 as written ships a blank page.

### Why each filter fails

**The ±5 mm strike box is far tighter than intended.** It is a square two-sided
window on both axes simultaneously, not a 5 mm radius. Across all clubs it keeps
75 of 398 shots with impact data (19%):

| Tolerance | Shots kept (of 398) |
|---|---|
| ±3 mm | 26 |
| ±5 mm | 75 |
| ±8 mm | 152 |
| ±10 mm | 205 |
| ±15 mm | 311 |

**The club-speed windows were estimated, and the estimates are wrong for this
player.** Observed vs specified:

| Club | Spec window | Observed p25–p75 | Observed median | Overlap |
|---|---|---|---|---|
| 5 Iron | 83–86 | 81.1–83.0 | 82.1 | top tail only |
| 6 Iron | 81–84 | 80.4–81.1 | 80.7 | **almost none** |
| 7 Iron | 79–83 | 78.7–83.0 | 82.0 | good |
| 8 Iron | 77–81 | 72.8–76.6 | 75.3 | **almost none** |
| 9 Iron | 75–79 | 76.6–77.5 | 76.9 | good |
| PW | 73–77 | 74.2–78.0 | 77.2 | partial |
| 50 Wedge | *unresolved* | 65.9–75.0 | 73.3 | — |

**The smash-factor windows are too low**, because the T250 lofts are strong and
this player's smash runs above generic amateur charts. The observed club mean sits
at or above the top of the specified window for the 5-iron (1.404 vs 1.34–1.40),
6-iron (1.400 vs 1.31–1.37) and 9-iron (1.306 vs 1.24–1.30). The filter is
discarding the player's *best* strikes as out-of-range.

### The 50° wedge gate is already answered by the data

The roadmap blocks item 10 on asking the owner for an estimated 50° wedge club-speed
range, and forbids extrapolating one. That gate can be closed without guessing and
without asking: **the database already contains 45 measured 50-Wedge club speeds**
(median 73.3, p25–p75 65.9–75.0, range 56.5–78.3).

Web research confirms there is no good external source to borrow here. Published
swing-speed charts (upyourclub, Flagstick, golfnio) stop at the pitching wedge and
do not cover gap wedges at all; the one usable cross-check is club speed as a
percentage of driver speed, where this player's PW sits at ~75% of their 98.5 mph
driver median — tour-like, and well outside the 83% a generic 15-handicap chart
would predict. Any borrowed number would have been wrong.

### Recommendation: self-calibrating windows, not hard-coded tables

Derive each club's qualification window from that club's own observed distribution
rather than from a static table. Tested recipe (±8 mm strike, club speed ≥ that
club's p25, smash ≥ that club's median):

| Club | Qualifying | Well-struck carry | All-shot carry | Gap to next |
|---|---|---|---|---|
| 5 Iron | 6 | 180.2 | 153.5 | 5.3 |
| 6 Iron | 4 | 174.9 | 166.8 | 14.3 |
| 7 Iron | 25 | 160.6 | 148.8 | 14.6 |
| 8 Iron | 12 | 146.0 | 134.0 | 5.0 |
| 9 Iron | 6 | 141.0 | 137.3 | 12.9 |
| PW | 6 | 128.1 | 121.7 | 18.4 |
| 50 Wedge | 8 | 109.7 | 96.9 | — |

Every club qualifies, six of seven clear the five-shot threshold, and the result is
an actually actionable finding: **the 5i/6i pair overlaps (5 yd) and the 8i/9i pair
overlaps (5 yd), while PW→50° is an 18-yard chasm.** That is precisely the insight
the feature exists to surface, and the hard-coded version would have shown nothing.

A simpler fallback (±8 mm strike only, no speed/smash filter) also gives every club
≥5 shots, but it leaves the 9-iron reading *longer* than the 8-iron — the
self-calibrating version is the better default.

### Is ±8 mm defensible? Public research says: use a radius, and 8 mm is strict

The ±8 mm figure in the first draft of this analysis was an empirical pick from
this database, not a researched threshold. Checking it against published work
changes the recommendation.

**What the literature actually defines.** The closest published comparator is a
2026 NHSJS launch-monitor study of commercial golf balls, which is an unusually
good match for this use case: a single experienced golfer at ~100 mph driver speed,
TrackMan, 331 seven-iron shots, with an explicit "well-struck subset" filter.

> "Impact must have been made within 16 mm of the club face center for the
> seven-iron and 25 mm of the club face center for the driver for a shot to be
> considered as a valid data point."

That filter retained **255 of 327 seven-iron shots (78%)**. So the only published,
numerically stated "well-struck seven-iron" definition found is a **16 mm radius**,
and it is designed to keep roughly three-quarters of shots — it excludes genuine
mishits, not merely imperfect strikes.

**What "sweet spot" means by contrast.** Andrew Rice's TrackMan-based research
reports that "better golfers (single figure handicaps or better) hit the sweet spot
or center of gravity **less than 20% of the time**." PARennial's TrackMan parameter
guide says skilled players keep strikes "within a few millimeters of center," while
"misses of 10 to 20 mm are common for everyday golfers." Betzler et al. (2012,
*J Sports Sci*, 285 participants) established that low-handicap golfers have
significantly lower impact-location variability than high-handicap golfers, with
shot-to-shot strike variation "commonly several millimeters and occasionally more
than a centimeter" even among skilled players under controlled conditions.

**How this database compares.** Radial miss from face centre, all clubs
(n=398 with impact data): median 10.7 mm, mean 11.9 mm, p75 16.0 mm, p95 24.5 mm.

| Threshold | Shots kept (radius) | Shots kept (square box) |
|---|---|---|
| 5 mm | 15.3% | 18.8% |
| 8 mm | 32.4% | 38.2% |
| 10 mm | 45.2% | 51.5% |
| 12 mm | 55.8% | 64.1% |
| 16 mm | **74.9%** | 80.7% |

Two independent validations fall out of this:

- At a 16 mm radius this database keeps **74.9%** of all shots and **89.2%** of
  seven-iron shots, against the published study's **78%** for a seven-iron. Same
  club, same launch monitor, same ~100 mph profile, near-identical result. This
  player's strike dispersion is normal for their profile — the filter was the
  problem, not the striking.
- At ±5 mm this database keeps **18.8%** of shots (15.3% on a radius), against
  Rice's "<20% of the time" for single-digit handicaps. The original ±5 mm spec is
  therefore not a "well-struck" filter at all — **it is a sweet-spot filter**, and
  it is behaving exactly as the literature predicts a sweet-spot filter should.

**Conclusion on ±8 mm: it is not supported as a "well-struck" threshold.** It is
roughly 3× stricter in area than the only published seven-iron definition, and it
was chosen to make this dataset produce output rather than from any source. It is
a reasonable *middle* tier, but it should not be presented as the researched answer.

**Use a radius, not a square box.** Three reasons:

1. Every published definition found is radial ("within 16 mm of the club face
   center"), so a box is not comparable to any external benchmark.
2. A box ranks strikes incoherently: a 7 mm-high/7 mm-toe strike (9.9 mm radial)
   passes a ±8 mm box while a 9 mm-toe/0 mm-high strike (9.0 mm radial, objectively
   more centred) fails it.
3. Item 9 already plans `mean(sqrt(offset² + height²))` as its headline strike
   statistic, so a radial tolerance keeps the two features consistent.

One caveat on the box specifically: horizontal dispersion in this data is
consistently ~1.5× vertical (per-club offset SD 7.3–10.8 mm vs height SD 4.2–8.5 mm),
so a symmetric square window rejects disproportionately on the heel/toe axis. If a
non-radial window is ever wanted, it should be an ellipse, not a square.

**Suggested item 10 changes:**

- Replace the two static tables with per-club percentile windows computed from the
  scoped data, and show the resolved thresholds in the UI so they stay inspectable.
- Switch the strike filter from a ±mm square box to a **radial** tolerance, and
  offer three sourced tiers rather than one hard-coded number:

  | Tier | Radius | Keeps (this data) | Basis |
  |---|---|---|---|
  | Sweet spot | 5 mm | 15% | Rice: single-digit handicaps <20% of the time |
  | Well struck | 10 mm | 45% | midpoint; ~this player's median radial miss |
  | Clean contact (default) | 16 mm | 75% | NHSJS 2026 published 7-iron cutoff |

  Default to **16 mm** for the headline gapping numbers, because that is the
  threshold with published backing and it keeps per-club samples large enough for
  the mean carry to mean anything. Let the user tighten to 10 mm or 5 mm to see how
  the gaps change — with the sample count shown at each tier, which is itself the
  useful feedback.
- Keep the static tables only as an optional "reference criteria" mode, clearly
  labelled, so the current spec is not lost.
- Close the 50° wedge gate using measured data; no owner input needed.
- Add a test asserting the default recipe yields non-empty results on the sample
  fixture — the current spec would have passed every unit test and still shipped a
  blank page.

This is a product-level change to a researched item, so confirm the direction
before implementing.

---

## 2. Item 6 (Trends redesign) — per-session trend tests are not viable

The statistics gate asks whether to use Theil–Sen regression, Mann–Kendall, or
bootstrapped first-vs-second-half comparison, and whether to add scipy.

**Research says all per-session options are underpowered here.** Mann–Kendall needs
a minimum of 4 observations, is "mathematically possible" at 5, and guidance
(USEPA 2009; Statistics How To; hydroblog) consistently recommends **at least 8–10
detected points** before the result is trustworthy. Below n≈10 the normal
approximation for Var(S) does not hold and exact probability tables are required.

Actual per-club session counts:

| Club | Sessions | Shots |
|---|---|---|
| 7 Iron | 8 | 95 |
| Driver | 8 | 69 |
| 50 Wedge | 7 | 47 |
| 5 Iron | 6 | 45 |
| 8 Iron | 6 | 43 |
| Pitching Wedge | 6 | 40 |
| 56 Wedge | 3 | 20 |
| everything else | 1–2 | 3–14 |

The best-covered club in the bag has **8 sessions** — exactly at the floor where
Mann–Kendall becomes marginally defensible, and only two clubs reach it. Nine of
fourteen clubs have ≤3 sessions. There is also a six-month gap (2026-01-14 →
2026-07-30), so the series is not evenly spaced and a slope-per-session statistic
would be misleading even where n is adequate.

Sessions also confirm the premise: median clubs-per-session is 2–3 (range 1–7),
so per-session-per-club lines really are as sparse as the item claims.

**Recommendation:** resolve the gate as *pooled shot-level only*.

- Drop per-club-per-session Theil–Sen and Mann–Kendall from scope. They cannot earn
  a verdict on 2–8 points and will manufacture false confidence.
- Build on the existing `rolling()` shot-level machinery, where n is 40–95 per club
  rather than 2–8. Add `session_date` as customdata so the x-axis can be calendar
  time rather than shot index, as the item already notes.
- For the "am I improving?" verdict, use a numpy percentile bootstrap of
  first-half-vs-second-half robust σ over *shots*, not sessions. This needs no new
  dependency.
- **Do not add scipy.** The only thing it buys is `theilslopes`, which this analysis
  removes from scope.
- Set one minimum-data policy in shot counts, not session counts — the item
  correctly flags that two different gates exist today (`not empty` vs
  `nunique() > 1`).
- Show the six-month gap explicitly on any calendar-time axis rather than
  interpolating across it.

---

## 3. Item 4 (carry-distance redesign) — research supports the plan

The proposed direction (drop the quartile box; show min→max line + p20–p80 band +
typical-carry tick + jittered dots) matches visualization guidance closely.

- Box plots need roughly **20+ observations per group** before quartiles and outlier
  fences mean anything (Minitab guidance via Statohub; dotplotmaker; visualizing.org).
- Below that, the recommended replacement is an **individual-value or jittered dot
  plot** showing every observation.
- Weissgerber (Circulation 2019; ANU repository) is more specific and directly
  applicable: for small n, **emphasize the dots and de-emphasize or delete the box**,
  jitter symmetrically, make box width proportional to n, and put n in the axis label.

Against the real data this is decisive: only the 7-iron (95), Driver (69), 50 Wedge
(47), 5 Iron (45), 8 Iron (43) and PW (40) clear n=20 *pooled across all time*. Per
scope — and especially `scope=latest` — nearly every club falls below it. The
current box plot is overinterpreting small samples almost everywhere.

**Additions to the item worth making:**

- Put the per-club **n in the lane label** (e.g. `7 Iron (95)`), per Weissgerber.
  Cheap, and it is the single clearest honesty signal.
- Define the small-n fallback explicitly: below some n, draw the min→max line and
  dots but suppress the p20–p80 band rather than drawing a band off 4 points. Reuse
  whatever threshold item 6 settles on so the app has one policy.
- Scale band opacity or thickness with n rather than drawing every band identically.
- `np.percentile`'s default linear interpolation is fine; just pin the `method`
  argument explicitly so test expectations do not drift across numpy versions.
- Delete the CLI-parity paragraph (see §0).

---

## 4. Item 7 (chat assistant) — tool-calling gate, and what to verify

The gate is "verify the local endpoint's tool-calling support before building the
loop." Research narrows this to a single concrete check.

If the endpoint is `llama-server` (llama.cpp), per its own `docs/function-calling.md`:

- OpenAI-style tool calling requires the server to be started with **`--jinja`**.
  Without it, tool calls do not work regardless of model.
- Tool support is advertised for "~any model": models with a native tool-call
  template (Llama 3.1/3.3, Hermes 2/3, Qwen 2.5, Mistral Nemo, Functionary,
  Command R7B, DeepSeek R1, GPT-OSS) use it; everything else falls back to a
  **generic path** that works but "may consume more tokens and be less efficient."
- **Parallel tool calls are off by default** and need `"parallel_tool_calls": true`
  in the request body, and are only supported on some models.
- Aggressive KV-cache quantization (e.g. `-ctk q4_0`) "can substantially degrade
  tool calling performance" — worth knowing if the shared 8189 server runs quantized
  KV.

**The verification is two curl calls, not a build:**

1. `GET {LLM_BASE_URL}/props` — inspect `chat_template` / `chat_template_tool_use`
   to confirm the loaded model's template is tool-aware.
2. `POST {LLM_BASE_URL}/chat/completions` with a one-function `tools` array and a
   question that forces a call; check for `choices[0].message.tool_calls`.

Note the model named in the roadmap is `qwen3.8-flash-next`, which is not on the
native-handler list — expect the generic path. That still works; budget extra
prompt tokens and keep the tool count small. The item's existing fallback (a
dedicated small tool-brain, as family_chat does) remains the right plan B.

Also confirmed: `requests` is already a runtime dep and `httpx` is dev-only and
stripped from the image, so the hand-rolled client really is the zero-new-dep
choice — the roadmap is correct here.

Design note from §2: the chat assistant should not expose per-session trend verdicts
as tools if item 6 concludes they are not statistically supportable.

---

## 5. Item 9 (impact heatmap) — the packaging gate closes for free

The item flags Hatchling static-file packaging as an unverified risk requiring a
`pyproject.toml` `artifacts`/`include` rule, because `uv` was unavailable during
research.

Per the Hatch build-configuration docs, this risk does not apply:

- `packages = ["src/shotledger"]` is "semantically equivalent to `only-include`"
  with the path collapsed. Selection is **directory/pattern based, not
  Python-file based** — every file under the listed directory ships, `.js` and
  `.svg` included.
- `artifacts` is only needed for files that are **gitignored or build-generated**.
- The two settings that *would* drop assets are `only-packages = true` and
  `skip-excluded-dirs = true`.

Checked against this repo:

- `pyproject.toml` has `packages = ["src/shotledger"]` and **no** `exclude`,
  `include`, `only-packages`, or `skip-excluded-dirs` rules.
- `.gitignore` covers `.venv/`, `__pycache__/`, `*.pyc`, `.pytest_cache/`,
  `output/`, `data/`, and `src/shotledger/_buildinfo.py` — **nothing matching
  `.js` or `.svg`**.
- Jinja templates already ship to the container through exactly this mechanism,
  which is the existing proof that it works.

**Conclusion: no `pyproject.toml` change is needed for `web/static`.** Remove that
step and the associated risk from item 9; keep the wheel-inspection smoke test as
cheap confirmation, but it should pass first time. The FastAPI mount-before-catch-all
ordering requirement in the item is still correct and still matters.

Everything else in item 9 (Canvas clipping, Silverman bandwidth, relative-density
legend, face-on orientation) was well researched and needs no revision. One
consistency note: item 9 sets its normal-heatmap threshold at n≥5 citing item 10's
five-shot rule — if item 10's thresholds change per §1, keep these two numbers
deliberately linked or deliberately independent, but decide which.

---

## 6. Item 8 (dispersion corridor) — no research will settle this

This is a pure product preference between two coherent designs: the shipped
rotated equal-scale map versus the originally proposed tall corridor with decoupled
side bounds. Both are defensible; equal-scale is the more honest default because it
does not distort the relationship between side miss and carry, and tests currently
enforce it.

**Recommendation: close item 8 as "accepted alternative"** and record the equal-scale
decision, unless there is a specific read the current map makes hard. Leaving it open
as a research item will not resolve it — there is nothing left to research.

---

---

## 7. Systematic outlier audit — other claims that fail verification

Having found three specifications that did not survive contact with the data
(§0, §1, §2), the remaining checkable claims in TODO.md were audited the same way.

### 7a. Deleted code still carrying scope

| Symbol | Status | Scope affected |
|---|---|---|
| `charts.py` (whole module) | **gone** | items 4, 6 — CLI parity |
| matplotlib | **not a dependency** | item 6 dependency list |
| `dispersion_pattern()` | **gone** — 0 refs in `src/` | item 5 shapes→traces conversion |
| `X_HALF` | gone | item 8 (already noted correctly) |

`dispersion_pattern()` is a new finding. Item 5 devotes a substantial sub-task to
converting its layout `shapes` and five decorative legend entries into toggleable
traces, and item 8 references it too. The function does not exist. **Item 5 can be
closed outright rather than "done in substance with minor differences."**

### 7b. The `/tmp` sample database is gone

The header and the "Completed since the last audit" section record
`/tmp/shotledger-sample/shotledger.db` (120 shots) as a deliverable, and the
"Verification still needed" section depends on it. `/tmp` is ephemeral and the
directory no longer exists. Either commit the generator as a test fixture or stop
listing it as completed work.

### 7c. Every line reference has drifted

Measured against the current tree:

| Reference | Claimed | Actual |
|---|---|---|
| `figures.distance_box` | :22-43 | :30 |
| `figures._club_palette` | :208-213 | :353 |
| `figures._gap_bands` | :323-339 | :504 |
| `figures.fairway_dispersion` | :342-422 | :525 |
| `figures.rolling_spread` | :425 | :605 |
| `figures.trend_lines` | :444 | :625 |
| `stats.club_stats` | :7-31 | :18 |
| `stats.club_history` | :44-57 | :66 |
| `dispersion.improvement` | :260-283 | :271 |
| `store.load_shots` | :138 | **:319** |
| `api.create_app` | :22 | :29 |
| nav block `base.html.jinja` | :45-52 | :65-72 |
| README env table | :86-100 | ~:112-117 |
| `config.py` | "27 lines" | 77 lines |
| `_fairway_panel.html.jinja` | "9 lines" | 24 lines |
| `test_fairway.py` | "210 lines" | 383 lines |

`figures.py` has drifted ~180 lines and `store.load_shots` by 181. These are hints,
not locations; implementation should grep for symbol names. Worth a note at the top
of TODO.md rather than a mass re-numbering that will go stale again.

### 7d. Claims that were checked and **hold**

Not everything failed. These were verified correct:

- **Item 9's 2–8 mm KDE bandwidth clamp is well chosen.** Silverman bandwidths
  computed per club on the real data land between **1.34 and 5.66 mm** across all
  14 clubs. The 8 mm maximum never binds; the 2 mm minimum binds only twice, on
  n=3 and n=14 samples — exactly the degenerate case it exists for.
- **Item 6's premise about sparse sessions is correct** — median clubs-per-session
  is 2–3, range 1–7.
- **Item 7's dependency reasoning is correct** — `requests` is a runtime dep,
  `httpx` is dev-only and stripped by `--no-dev`, so hand-rolling is genuinely
  zero-new-dep.
- **Item 9's "no schema migration" claim is correct** — `impact_offset` and
  `impact_height` are present in the `shots` table and populated.
- Symbols `_check_origin`, `ScrapeRequest`, `jsonable`, `_records`,
  `register_pages`, `_loft_and_family`, `_ellipse_trace`, `_club_palette`,
  `_gap_bands`, `rolling_spread`, `trend_lines`, `_scaled_view` all still exist.

### 7e. Fixture-vs-reality gaps that will weaken planned tests

- **Item 9 assumes impact data is always present** (true in the 40-shot fixture).
  The real database is missing it on **27 of 425 shots (6.4%)**, concentrated in
  the 8 Iron (8), PW (6), 50 Wedge (4) and Driver (4). The planned missing-value
  tests cannot rely on the fixture — they need synthetic null/NaN rows.
- **No putter and no unknown club exist in the data**, and `handedness` is
  `'Right'` for all 425 shots. Item 9's putter/unknown "face unavailable" state
  and any left-handed handling are untestable against real data — cover with
  synthetic rows or scope them out of v1 explicitly.
- **Item 4's stated design target of "~10–20 shots per club" is wrong at both
  ends.** All-time per-club counts run 3–95; a latest-session scope yields 7–8
  shots across just 1–2 clubs. The redesign must look right for both.

### 7f. Cross-cutting: four different small-sample policies

Items 4, 6, 9 and 10 each independently define a minimum-sample rule (item 9's
n≥5 heatmap threshold explicitly borrows item 10's five-shot rule, which §1 now
changes). Item 6 already flags that two different "enough data" gates exist in the
current code (`not empty` vs `nunique() > 1`). **Pick one app-wide policy**,
expressed in shot counts, and have all four items reference it.

## Revised execution order

The audited order was 4 → 8 → 6 → 7 → 9 → 10. Suggested revision:

1. **Close items 8 and 9's packaging gate** (§5, §6) — zero code, removes two gates.
2. **Correct the stale scope in items 4, 5 and 6** (§0, §7a) — zero code, removes
   real work, including closing item 5 outright.
3. **Item 4** — unchanged position; research supports the plan, add the n-labelling
   and small-n band policy.
4. **Item 10, re-specified** — promoted. It now has a validated recipe that produces
   a real finding (the 5i/6i and 8i/9i overlaps), it is independent of everything
   else, and the blocking gate is gone. Needs sign-off on the self-calibrating
   change first.
5. **Item 6, narrowed** — pooled shot-level only, no scipy, no per-session tests.
6. **Item 9** — unchanged.
7. **Item 7** — still last; run the two-curl `--jinja` check early and cheaply so
   the fallback decision is known well before the build starts.

## Decisions taken (2026-12-22)

These were resolved on best available evidence rather than left open. Each is
reversible; the reasoning is recorded so it can be re-litigated with new data.

1. **Item 10 criteria — adopt the self-calibrating version.** Per-club speed and
   smash windows derived from the scoped data (speed ≥ club p25, smash ≥ club
   median), with the fixed tables retained as an optional, clearly-labelled
   "reference criteria" strict mode. *Why:* the fixed tables yield 7 shots
   bag-wide and a blank page; the derived version yields a usable sample for
   every club and surfaces the real gapping defects. Self-calibration also means
   the feature does not rot as the swing changes.
2. **Item 10 strike tolerance — radial, 16 mm default.** Tiers at 5 mm (sweet
   spot), 10 mm (well struck) and 16 mm (clean contact, default), with the
   per-tier sample count shown. *Why:* 16 mm is the only published seven-iron
   definition and reproduces on this data (74.9% kept here vs 78% in the study);
   radial matches every published definition and ranks strikes coherently, which
   a square box does not. ±8 mm is explicitly rejected — it had no source.
3. **Item 8 — closed as accepted alternative.** Equal-scale rotated map stands.
   *Why:* a pure product preference between two coherent designs; equal-scale is
   the more honest default and the tests already enforce it. No research will
   settle it, so leaving it open costs attention for nothing.
4. **Item 6 — per-session trend verdicts dropped.** Pooled shot-level only.
   *Why:* the best-covered club has 8 sessions against a literature floor of
   8–10, nine of fourteen clubs have ≤3, and a six-month gap breaks even spacing.
5. **Item 5 — closed outright.** *Why:* `dispersion_pattern()` no longer exists,
   so the remaining sub-scope is unbuildable.
6. **Shared minimum-sample policy — adopted, in shot counts** (see below).
7. **`/tmp` sample database — commit a generator as a test fixture.** *Why:* a
   deliverable that evaporates on reboot is not a deliverable, and the real
   database cannot be committed (it is gitignored for good reason).

### The one minimum-sample policy

Replaces the four separate rules in items 4, 6, 9 and 10. Expressed in **shots**,
never sessions, because session counts are too small to carry a statistic here.

| Shots | Label | Behaviour |
|---|---|---|
| n < 5 | **insufficient** | show raw values/points only; no band, interval, density or verdict |
| 5 ≤ n < 20 | **provisional** | show the statistic, marked provisional, with n visible |
| n ≥ 20 | **established** | show normally, with n visible |

Both thresholds are grounded rather than picked. **5** is where this codebase's
own 20% trimming first removes anything (verified: `k = floor(5 × 0.2) = 1`) and
matches FlightScope's "at least five solid shots per club" gapping guidance.
**20** is the box-plot/quartile threshold from the visualization literature
(Minitab guidance; Weissgerber 2019), which is exactly the question item 4 asks.

Note the related sharp edge found in §8: `_robust_mask` cannot exclude anything
below **n = 10**, so "robust" equals "raw" for 75% of club+session rows today.
That is defensible (do not discard shots from a small sample) but it should be
surfaced in the UI rather than implied away by the word "robust".

---

## 8. Code audit — bugs found and fixed

Separate from the roadmap review: an audit of the implementation, starting from
the tests. Full suite went from **259 to 296 passing**, with no regressions.

### Fixed

**8a. Side distances could be inflated ~1000× under a millimetre feed**
(`units.py`, `parser.py`). `distance_to_yd` guessed metres-vs-millimetres from
each value's own magnitude (`> 2000` ⇒ mm). That reasoning holds for Carry
("never under ~30 m") but the same function was applied to `CarrySide` and
`TotalSide`, which are legitimately under 2 m. Under a millimetre feed a 1.5 m
side miss (1500 mm) would be read as 1500 **metres** → 1640 yd. The live feed is
metric today, so this was latent, not active. Fixed by adding
`scale_for_carry()`: the unit is decided **once per shot from its carry** and
applied to all four distance fields. Covered by `tests/test_units.py`.

**8b. Figures emitted NaN/Infinity into the templates** (`figures.py`,
`dispersion.py`). `_num()` passed non-finite values through, and `_r()` mapped
NaN to None but let Infinity through. The `/dispersion` page was **actively
emitting a bare `NaN`** into its inline figure payload. Not a live crash —
figures are embedded as JavaScript literals (`renderFig("id", {...})`) where
`NaN` is a valid literal — but it is invalid JSON, so it would break under
`JSON.parse`, a `<script type="application/json">` block, or the planned
`/api/impact` payloads. Item 9's design explicitly requires JSON-safety. Both
now map non-finite to `None`, which is also Plotly's documented gap marker.
Infinity is reachable via `spread_pct` when a rolling carry mean is zero.

**8c. `_trimmed_mean` was biased upward by missing values** (`stats.py`).
`np.sort` places NaN last, so an unfiltered NaN made the trim asymmetric: it
discarded a real low value while the NaN survived at the top end.
`[1, 2, 3, NaN, 5]` returned **3.33** instead of **2.75**. NaNs are now dropped
before trimming. Latent today (no NaN carries in the database) but this feeds
`middle_60`, the headline "typical carry" statistic.

### Test-quality fixes

**8d. A test asserted the opposite of its name.**
`test_club_stats_avg_side_ignores_a_shank` asserted `avg_side == -19.7` — the
plain mean of `[-60, -3, 4]`, i.e. the shank dominating completely. With 3 shots
`k = floor(0.6) = 0`, so nothing is trimmed. Renamed to
`..._cannot_trim_a_shank_below_five_shots`, and a genuine
`..._trims_a_shank_at_five_shots` added alongside it.

**8e. The new page-level JSON tests were initially vacuous.** Verified by
mutation testing: reverting the `_num` fix did **not** fail them, because the
shared 40-shot fixture is a single dense session that never produces a NaN.
Added a `sparse_session_client` fixture reproducing the real-data shape (a club
with a one-shot session, which makes `lr_sigma_robust` undefined). The test now
fails under mutation on `/dispersion`, matching the real bug exactly.

**8f. Added coverage for previously untested behaviour** the roadmap flagged as
a gap: `improvement()`'s verdict strings and thresholds, and the `_robust_mask`
n≥10 cliff.

### Found, deliberately not changed

- **`_robust_mask` excludes nothing below n = 10.** "Drop the worst 10%, never
  below 8 shots" only permits an exclusion from n=10 up, so robust ≡ raw for
  **75% of club+session rows** in the real database. Arguably correct (do not
  discard from tiny samples) but it makes `improvement()`'s verdicts
  non-robust in most cases. Documented in a test rather than changed, since
  changing it alters behaviour the existing suite pins.
- **`_club_stats` centres the side robust-mask on the mean but the carry mask on
  the median**, while `aim_window` uses the median for both. Mean-centring is a
  weaker basis for outlier rejection. Low impact (identical results in the cases
  tested) so left alone, but worth aligning on the median if that code is
  revisited.
- **One shot in the database has a carry of 0.0064 yd** (5 Iron, 2026-11-24) —
  a TrackMan mis-detection. It survives every filter and is the kind of value
  that makes `spread_pct` explode. Consider a minimum-carry sanity filter at
  ingest.
