# Well-struck iron gapping — product and implementation design

Date: 2026-12-22  
Status: implemented contact-first profile; personal remembered-shot validation remains a follow-up (no recall labels are stored)

Roadmap: `TODO.md` item 10

## Current build contract

**Question:** “When I make good contact with this club, what flight and carry do I usually get now?” Start from observable contact, then describe the golfer's own outcomes. A centred strike is evidence, not a verdict: a centred pull or a thin shot can still be a poor result. Don't define a good shot by its length and then report that good shots go farther.

1. **Identify comparable strikes.** Within the existing visible-shot/date scope and supported bag, count finite impact pairs with `hypot(offset_m, height_m) ≤ radius_mm / 1000`, before rounding. Start with 16 mm as an inspectable near-centre proxy, with 10 and 5 mm alternatives. It is a seven-iron research precedent, not a universal sweet spot. No speed, smash, straightness or carry cutoff. Missing impact means **contact unknown**, even when ball speed is high. A known partial wedge can be well struck; keep it separate from stock-distance gapping where intent is known. When intent is unknown, label the mix rather than inferring intent from speed.
2. **Describe the personal pattern.** Per club show near-centre / impact-measured counts, unknowns, dates and a linked shot list. Lead with median carry; alongside it show median lateral finish, launch angle, spin and smash. Use observed middle-half ranges (p25–p75, linear interpolation) to show variation when there are ≥5 finite observations for a metric; below five show the actual observations. Show metric-specific counts. Speed is optional context. Missing spin or speed must not erase evidence of contact. A centred shot outside the usual flight range remains in the profile and is worth inspecting, not silently disqualified. These summaries describe individual metrics, not a predicted joint flight or a confidence interval.
3. **Let the profile evolve without moving the goalposts.** Use a rolling recent period (proposed starting view: last 90 calendar days ending on the latest visible practice date). Show the bounds, number of practice dates and an all-history option; never silently backfill a sparse period. Compare with the preceding equal-length, non-overlapping period for the same club, shot intent if known, and radius. Hold the contact definition fixed so both the *frequency* of near-centre strikes and their *outcomes* can improve. If only one date is available say so. When evaluating an individual shot against history, use only earlier practice dates; with none, show its measurements without a comparison.
4. **Keep gapping downstream.** From the same `/api/gapping` and `/gapping` result, use mean finite carry for adjacent-club gaps; label it separately from median profile carry. Show selected radius, n, and shot IDs. The selected club highlights rather than filters the bag. Keep all seven bag positions, never bridge absent clubs, require ≥5 observed carries per side for a reviewable gap, and show null when no carry is available.
5. **Check against measured shots.** In the primary archive report the tests use
   (`raw/ac1c6c31-ba08-4a25-bcab-f33e0e9b8362`, one date, ten visible shots per club;
   the former `tests/fixtures/sample_report.json` was a copy of it and is removed),
   `parser.parse_report` gives:

   | Club | Within 5 / 10 / 16 mm | Median carry at 16 mm | Median smash at 16 mm |
   |---|---:|---:|---:|
   | 7 Iron | 0 / 4 / 9 | 158.0 yd | 1.365 |
   | 8 Iron | 3 / 6 / 9 | 148.3 yd | 1.333 |
   | Pitching Wedge | 2 / 5 / 7 | 121.8 yd | 1.235 |
   | 50 Wedge | 1 / 5 / 9 | 108.2 yd | 1.168 |

   At 16 mm there are **34 contact candidates and two reviewable pairs** (7i–8i, PW–50°). Adding the formerly proposed speed/smash gates left only 11 shots. Neither count establishes strike quality. Validate the proxy by reviewing examples the golfer remembers as flushed, thin, partial or off-centre across several dates, including disagreements. If remembered good strikes cluster away from face centre for a club, revisit its reference location using separate dates for checking it. Don't tune the radius to get pleasing yardage gaps.

   Acceptance cases: centred slow swing, fast toe miss, centred pull, missing impact, missing speed, and the inclusive 3/4 mm boundary at 5 mm. New dates and hidden shots must update the visible profile; adding a later date must not change a comparison anchored to an earlier one. The specifications below are historical where they differ from this contract.

## Implementation validation (2026-12-22)

- The public 40-shot fixture reproduces the table above through `parser.parse_report`
  and the new pure calculation: 34 candidates at 16 mm, 20 at 10 mm and 6 at 5 mm;
  the two reviewable pairs are 7i–8i and PW–50°.
- Parsing all 23 available raw reports produced 429 importable rows. The new
  calculation independently reproduced the raw contact counts recorded in
  `2026-12-22-fixture-research.md` (for example 7 Iron: 17/47/82 at 5/10/16 mm;
  50 Wedge: 6/23/36). This checks units, finite-pair handling and aggregation,
  not whether a radius matches a golfer's subjective memory.
- Raw examples inspected include centred slow/partial shots, a centred 7-iron
  pull, high-speed off-centre misses, and incomplete impact pairs. They are useful
  edge-case evidence, but the archive has no remembered-quality labels. No
  personal “flushed/thin/partial” validation is claimed without the golfer's
  recall; that remains an explicit follow-up rather than an invented result.

## Original design (strict criteria and presentation reference)

## 1. Purpose and user question

Answer one question without changing the existing dashboard:

> “When I strike the face near its centre and produce club speed and smash factor
> in the expected range for a club, what carry distance and adjacent-club gaps do
> I actually get?”

This is a filtered analysis of carry, not a replacement for all-shot statistics,
a dispersion analysis, or an automatic club-loft recommendation. The page should
make the qualifying shot set inspectable so a small or inconsistent sample is
obvious before the user interprets a gap.

## 2. Settled product decisions

- Add a dedicated **Gapping** page at `GET /gapping` and a **Gapping** navigation
  link after **Dispersion**. Do not add a panel, trace, column, or series to the
  existing Overview, Dispersion, Trends, club, report, or Shots views.
- Use the **mean of qualifying carry** as the primary distance for each club.
  Show qualifying median and shortest–longest range as secondary context.
- Include the 5- through 9-irons, pitching wedge, and 50° wedge. The 50° wedge
  cannot qualify shots until its estimated club-speed range is supplied; show an
  explicit unavailable-state explanation rather than borrowing or extrapolating
  another club's range.
- Use an inclusive **±5 mm** tolerance independently for impact height and impact
  offset. A shot must be within the rectangle around face centre in both axes;
  this is not a radial-circle test.
- Require club speed and smash factor to be inside their respective inclusive
  club-specific ranges. Require valid carry and both impact measurements.
- Treat **five or more qualifying shots** as the review threshold. Fewer than five
  remain visible and labelled **Provisional**; they are not silently discarded.
- Reuse the existing scope, date, and hidden-shot query. When `club` is selected,
  keep the full supported bag for summary/gap context and highlight the selected
  club and its qualifying shots. This deliberately differs from literally passing
  the store's exact-club filter, which would make adjacent gaps impossible.
- Use a dedicated page with three main presentations: a club summary table, a
  dedicated carry/gap visualization, and a qualifying-shot list. No changes to
  existing visual payloads.

## 3. Research basis

TrackMan defines impact height as vertical distance above/below face centre and
impact offset as horizontal heel/toe distance from face centre. Smash factor is
ball speed divided by club speed and describes energy transfer; impact location,
dynamic loft, and other factors also affect it. Therefore smash factor supplements
but does not replace the two strike-location measurements.

Sources:

- https://support.trackmangolf.com/hc/en-us/articles/39724519074843-Parameters-Impact-Height-Tee-to-Green
- https://support.trackmangolf.com/hc/en-us/articles/39724554752155-Parameters-Impact-Offset-Tee-to-Green
- https://support.trackmangolf.com/hc/en-us/articles/39726314021915-Parameters-Smash-Factor-Tee-to-Green

Gapping guidance supports average carry from repeatable shots and removing
mishits. FlightScope suggests at least five solid shots per club as a starting
point; it does not establish five as a statistical confidence guarantee. The UI
must therefore call smaller samples provisional rather than precise.

Sources:

- https://flightscope.com/blogs/blogs/club-gapping-with-mevo-getting-started
- https://www.hirekogolf.com/blog/post/guide-to-gapping-your-irons-correctly-solving-iron-distance-gaps

Use carry rather than total distance because roll and ground conditions affect
total distance. Do not prescribe a loft bend from these observations alone;
conditions, swing speed, ball, and sample consistency also matter.

## 4. Exact qualification rules

### Stored data and units

The existing `Store.load_shots()` result already contains every required field:
`club`, `carry_yd`, `club_speed_mph`, `smash_factor`, `impact_height`, and
`impact_offset`. Hidden shots are absent from this query, and rebuilding from raw
JSON preserves the fields. No schema migration or re-scrape is needed.

TrackMan impact values are stored in **metres**. Convert only for display by
multiplying by 1000. Qualification uses stored units directly:

```text
valid strike =
    impact_height is present and finite
    and impact_offset is present and finite
    and abs(impact_height) <= 0.005
    and abs(impact_offset) <= 0.005
```

The boundaries are inclusive. Null, NaN, infinity, or non-numeric values do not
qualify. Do not let pandas/SQLite missing numeric values become zero and appear
centred.

### Club criteria

Club aliases are normalized to canonical display names before lookup. Supported
canonical names are `5 Iron`, `6 Iron`, `7 Iron`, `8 Iron`, `9 Iron`,
`Pitching Wedge`, and `50 Wedge`; `PW` is an accepted pitching-wedge alias.
Unsupported clubs are excluded from qualification but counted in page-level
explanation if useful.

| Canonical club | T250 loft | Club speed mph (inclusive) | Smash factor (inclusive) |
| --- | ---: | ---: | ---: |
| 5 Iron | 24° | 83–86 | 1.34–1.40 |
| 6 Iron | 27° | 81–84 | 1.31–1.37 |
| 7 Iron | 30.5° | 79–83 | 1.30–1.36 |
| 8 Iron | 34.5° | 77–81 | 1.28–1.33 |
| 9 Iron | 38.5° | 75–79 | 1.24–1.30 |
| Pitching Wedge | 43° | 73–77 | 1.18–1.25 |
| 50 Wedge | 50° | **owner input required** | 1.12–1.20 |

A shot qualifies only when all applicable conditions pass:

```text
canonical club has a complete rule set
and carry_yd is present and finite
and club_speed_mph is within that club's range
and smash_factor is within that club's range
and the ±5 mm strike test passes
```

The page must show the rules, not hide them in code. A compact “How shots qualify”
details section can contain the criteria table and units explanation.

## 5. Query and filtering flow

Implement in this order:

1. Parse and validate the request using the same scope/date semantics as other
   scoped pages. Reversed ranges and `scope=latest` combined with explicit dates
   return the existing 400 errors.
2. Load visible shots with `Store.load_shots()` using scope and dates, but do not
   pass the optional display-highlight club into SQL for the main gapping analysis.
3. Normalize club names and apply the pure qualification function row by row.
4. Build summaries for every supported club represented in the scoped data,
   including zero-qualifying-shot rows where there were total shots.
5. Calculate gaps only between canonical adjacent clubs in bag order. If an
   intermediate club has no qualifying data, do not skip it and label the result
   as a direct adjacent-club gap.
6. Apply the optional club highlight to presentation and the shot list. If the
   selected club is unsupported or absent, show a clear state without changing
   the underlying full-bag calculations.
7. Return one JSON-safe result object used by both the HTML route and JSON API.

The existing latest-session behaviour remains unchanged: latest means the latest
session in the database, then other predicates are applied. Do not silently redefine
it as the latest session containing the selected club.

## 6. Page layout, top to bottom

### A. Header and explanation

- Title: **Well-struck gapping**.
- One-sentence explanation of the three requirements: centre strike, expected
  club speed, and club-appropriate smash factor.
- A prominent note: “Mean qualifying carry is a fitting observation, not an
  automatic loft adjustment. Fewer than five qualifying shots is provisional.”
- A details/summary section, collapsed by default, containing the full criteria
  table, ±5 mm rule, stored/display units, and 50° wedge unavailable note if needed.

### B. Scope and club controls

Reuse the existing all/latest links, date inputs, last-1/3/6/12-month presets,
and Apply/Clear behaviour. Add a club selector containing all clubs plus the
supported bag. Preserve `scope`, `from`, `to`, `since`, and `club` in generated
links. The club selector controls highlighting/drill-down; it does not remove the
other clubs from gap calculations.

### C. Headline sample cards

Show:

- Scoped visible shots.
- Qualifying shots across the supported bag.
- Clubs with at least five qualifying shots.
- Actual scoped date range or session count.

These are new page-level cards, not additions to the Overview cards.

### D. Club summary table

Columns, in bag order:

| Column | Meaning |
| --- | --- |
| Club | Canonical club name; highlight selected club |
| Loft | Supplied T250 loft |
| Total shots | Visible scoped shots for that club |
| Qualified | Qualifying shot count |
| Qualifying rate | Qualified / total, shown as a percentage when total > 0 |
| Mean carry | Primary mean qualifying carry in yards, or — |
| Median carry | Secondary median qualifying carry, or — |
| Carry range | Shortest–longest qualifying carry, or — |
| All-shot mean | Context only, calculated on the new page; or — |
| Mean difference | Qualifying mean minus all-shot mean, or — |
| Status | Provisional, Review sample, No qualifying shots, or Speed range needed |

Rounding is presentation-only: carry to one decimal consistently,
smash to two decimals in shot details, and impact to whole millimetres. Calculations
use unrounded stored values. Empty values render as `—`, never `nan` or `None`.

The selected club row receives a visual highlight and an accessible label. On narrow
screens the table scrolls horizontally like existing data tables.

### E. Dedicated carry and gap visualization

Use a new Plotly figure generated only for this page, rendered through the existing
`renderFig()` helper. Suggested visual encoding:

- One point per club at `(bag-order index, mean qualifying carry)` with club name
  in the hover and y-axis labelled carry (yd).
- Connect only adjacent clubs for which both means exist; do not draw a line over
  a missing intermediate club.
- Use hollow/open markers or a distinct style for provisional clubs.
- Highlight the selected club without changing the other clubs' values.
- Annotate each available adjacent pair with its signed gap: longer-club mean
  minus shorter-club mean. A negative value means overlap/reversal; zero means equal
  mean carry; positive means the expected distance separation.
- Show absolute gap in the accompanying gap table. Do not hide negative gaps by
  taking an absolute value in the chart.
- Use the same canonical order as `clubs.py`; never sort by observed yardage.
- Provide a text/table alternative so the visualization is not the only way to
  read the result.

A second compact gap table is preferable to overloading the chart:

| Pair | Longer-club mean | Shorter-club mean | Signed gap | Absolute gap | Status |
| --- | ---: | ---: | ---: | ---: | --- |

Only true canonical adjacent pairs appear. If either side has fewer than five
qualifying shots, status is **Provisional**. If either side has no qualifying
shots, the pair is unavailable and shows `—`, not zero.

### F. Qualifying-shot list

Show a compact, scrollable table of qualifying shots with:

- Date/time and report link.
- Club.
- Carry.
- Club speed and its allowed range.
- Smash factor and its allowed range.
- Impact height and offset in millimetres.

Each row uses the existing `openShotPanel(shotId, reportId)` flow so the full shot
card and hide/unhide behaviour remain centralized. Include `report_id` and `shot_id`
in every row payload even if those columns are not displayed. Provide a club filter
through the existing selector and a count such as “Showing 12 qualifying shots.”
Do not add a second hiding mechanism.

If there are no qualifying shots, explain which requirement is most likely to need
review using counts for missing strike data, missing speed/smash, and out-of-range
values. Do not claim the golfer never strikes well; the current scope/rules may simply
be too selective.

### G. Empty, unavailable, and provisional states

Handle explicitly:

1. No visible shots in scope: reuse the app's helpful empty-state pattern and offer
   to clear dates/change scope.
2. Shots exist but no supported clubs: explain that this analysis covers only the
   configured irons/PW/50° wedge.
3. Supported shots but zero qualifying shots: retain total counts and show the
   qualification explanation rather than a blank chart.
4. Fewer than five qualifying shots: show values with **Provisional** labels.
5. 50° wedge without a speed rule: show **Speed range needed** and exclude it from
   qualification/gaps without affecting other clubs.
6. A missing intermediate club: show unavailable adjacent gaps and never bridge it.
7. One qualifying shot: show its carry and range but no claim of a stable average.

## 7. Calculation contract

Create `src/shotledger/gapping.py` with pure, testable functions and no FastAPI or
Jinja dependencies.

Suggested public result shape:

```json
{
  "criteria": {
    "strike_tolerance_mm": 5,
    "minimum_review_shots": 5,
    "clubs": [
      {
        "club": "7 Iron",
        "aliases": ["7 Iron", "7I"],
        "loft_deg": 30.5,
        "club_speed_mph": [79, 83],
        "smash_factor": [1.30, 1.36]
      }
    ]
  },
  "summary": {
    "scoped_shots": 40,
    "qualifying_shots": 12,
    "clubs_review_ready": 2,
    "date_from": null,
    "date_to": null
  },
  "clubs": [
    {
      "club": "7 Iron",
      "loft_deg": 30.5,
      "total_shots": 10,
      "qualifying_shots": 6,
      "qualifying_rate": 0.6,
      "mean_carry_yd": 154.2,
      "median_carry_yd": 153.8,
      "shortest_carry_yd": 149.1,
      "longest_carry_yd": 160.4,
      "all_shot_mean_carry_yd": 151.0,
      "mean_difference_yd": 3.2,
      "status": "review_ready"
    }
  ],
  "gaps": [
    {
      "longer_club": "7 Iron",
      "shorter_club": "8 Iron",
      "longer_mean_carry_yd": 154.2,
      "shorter_mean_carry_yd": 143.1,
      "signed_gap_yd": 11.1,
      "absolute_gap_yd": 11.1,
      "status": "review_ready"
    }
  ],
  "shots": [
    {
      "report_id": "…",
      "shot_id": "…",
      "session_date": "2026-12-01",
      "shot_time": "…",
      "club": "7 Iron",
      "carry_yd": 154.2,
      "club_speed_mph": 81.0,
      "smash_factor": 1.33,
      "impact_height_mm": -2,
      "impact_offset_mm": 1
    }
  ],
  "selected_club": "7 Iron"
}
```

The exact key names may be refined during implementation, but page and API must
share the same result. Include unavailable rows with null numeric values and a
status rather than dropping them silently. Ensure pandas/NumPy values are converted
to JSON-safe native values and NaN/Infinity never enters JSON.

Gap formula for canonical adjacent clubs `L` (longer) and `S` (shorter):

```text
signed_gap_yd = mean_carry(L) - mean_carry(S)
absolute_gap_yd = abs(signed_gap_yd)
```

Do not calculate a gap across a missing club. Do not use total shots, all-shot mean,
median, dispersion sigma, or total distance for the primary gap calculation.

## 8. API and application integration

- `GET /api/gapping`: reuse the documented scope/date filters. Accept `club` as the
  display highlight described above and document that semantic difference from
  `/api/shots?club=...`. Return the shared result object.
- `GET /gapping`: call the same loader and calculation, then render a new
  `gapping.html.jinja` template.
- `src/shotledger/web/pages.py`: add route and template context; reuse `_date_params`,
  `_scope_toolbar.html.jinja`, and existing display formatting where appropriate.
- `src/shotledger/web/templates/base.html.jinja`: add the Gapping nav link after
  Dispersion. Existing shot-panel JavaScript is reused unchanged.
- `src/shotledger/api.py`: add the JSON route using the shared filters and JSON-safe
  conversion. Existing endpoint response schemas remain untouched.
- `src/shotledger/gapping.py`: own criteria, aliases, qualification, summaries,
  statuses, and gaps. Keep display rounding in the web layer where practical.
- `tests/test_gapping.py`: pure calculation tests.
- `tests/test_api.py`: endpoint, filters, validation, OpenAPI, and JSON safety.
- `tests/test_pages.py`: route, navigation, table/chart/list presence, selected-club
  highlighting, filter preservation, and empty/provisional states.
- `README.md`: document the new page/API, criteria, units, highlight semantics,
  sample policy, and limitation on loft-fitting conclusions.

No new Python plotting package, JavaScript package, database column, raw-data
change, or frontend build step is required. Plotly is already used by the app.

## 9. Step-by-step implementation plan

1. **Lock the 50° wedge input.** Obtain its estimated club-speed range or approve
   the visible unavailable state. Add the complete rule to the criteria table.
2. **Implement pure criteria and qualification.** Add canonical aliases, inclusive
   ranges, finite-number checks, and the ±0.005 m strike test. Test boundaries first.
3. **Implement summaries.** Calculate total/qualified counts, mean/median/range,
   all-shot mean context, differences, rates, and statuses using unrounded values.
4. **Implement gaps.** Walk canonical adjacent pairs, preserve negative/zero gaps,
   and mark unavailable/provisional states. Test missing intermediate clubs.
5. **Build the shared result and JSON endpoint.** Add `/api/gapping`, shared filters,
   selected-club highlight semantics, OpenAPI documentation, and JSON-safe output.
6. **Build the page route and navigation.** Add `/gapping`, nav placement, scope
   controls, and full-bag/highlight behaviour. Preserve all filter parameters.
7. **Render the summary and explanation.** Add headline cards, criteria details,
   summary table, units, and all empty/unavailable states.
8. **Render the dedicated visualization and gap table.** Generate a page-only
   Plotly figure and accessible adjacent-pair table; do not alter existing figures.
9. **Render qualifying shots.** Add the compact list, criterion values, report links,
   and existing shot-detail sidebar integration.
10. **Polish responsive and accessible states.** Verify horizontal table scrolling,
    readable provisional/unavailable labels, selected-club highlight, and no `nan`
    or blank unexplained panels.
11. **Run regression and browser checks.** Run pure, API, and page tests plus the full
    existing suite. Check all/latest/date/club combinations, hidden shots, empty
    scopes, and narrow screens. Confirm existing pages are byte-for-byte unchanged
    except for the new navigation link.
12. **Document and close the roadmap item.** Update README and mark item 10 complete
    only after the 50° wedge behaviour and all acceptance tests are settled.

## 10. Acceptance criteria

- Every displayed number comes from the same qualification result as the API.
- Boundary values at ±5 mm, speed limits, and smash limits qualify; values just
  outside do not.
- Missing impact, speed, smash, or carry never qualifies as a valid shot.
- The selected club is highlighted while the full bag remains available for gaps.
- Mean qualifying carry drives the primary result; median/range remain visible.
- Fewer than five qualifying shots are visibly provisional.
- Negative, zero, and positive gaps are represented correctly.
- Missing intermediate clubs are never bridged.
- Hidden shots never appear in counts, summaries, charts, or shot lists.
- Existing graphs, tables, API response shapes, and shot-management behaviour are
  unchanged; the only shared UI addition is the Gapping navigation link.
- The page never presents a loft-bend recommendation as an automatic conclusion.
