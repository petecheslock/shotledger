# Strike-based site redesign

Date: 2026-12-23  
Status: implemented 2026-12-23 (see below) — original proposal kept as written

## Implementation status (2026-12-23)

Implemented: primary views reduced to Dispersion, Impact (Clubface) and the
gapping lanes, with gapping merged into the Overview behind one shared
All shots / Centre strikes toggle; audit-era language removed from primary
screens; the generic club-head outline and raster face art were deleted
(impact is now a neutral millimetre grid); Trends and its period-comparison
machinery were removed as statistically underpowered; density remains
unreleased and its dead server-side grid was deleted with the outline.
Not done: a centre-strike radius control (still the fixed 16 mm default)
and per-club face-density rendering.

## Problem

The current site presents too much of its internal accounting:

- excluded-shot counts;
- finite-versus-visible sample definitions;
- metric-by-metric observation counts;
- generic face schematics;
- dense period and contact tables.

These are implementation details. A golfer should see only:

1. where their shots finish;
2. where contact was made on the face;
3. what their contact normally produces;
4. whether the distance gaps between clubs make sense.

## Core product

Reduce the primary experience to three views.

### 1. Dispersion

Default view: all shots.

One landing pattern per club with left/right and forward/back spread. The map should answer:

- What is my normal miss pattern?
- Am I dispersing left/right or distance?
- How does this club compare with another club?

Controls:

- All shots / centre strikes / all other strikes
- Club selector
- Date scope

No sample-audit panel. Missing measurements simply do not appear on the map. Aggregate counts are shown only when they materially affect interpretation.

### 2. Clubface

One club at a time.

Replace the generic outline and table with a compact strike heat map:

- left/right contact distribution;
- high/low contact distribution;
- density based on centre-strike shots;
- optional all-strikes overlay for context;
- direct labels for toe and heel only.

Do not claim the outline is a specific club head. If no trustworthy head geometry is supplied, use a neutral face coordinate field and make that explicit through interaction, not explanatory text.

Centre strike starts at **16 mm radial distance** from face centre, the existing research-backed default. The radius control should be a simple toggle, not a statistics panel.

Raw dot mode remains useful for inspecting individual shots, but the default mode should be density when there are enough points for density to mean anything. Density remains gated on visual/accessibility verification.

### 3. Gapping

The page should answer one question:

> What does good contact normally produce with each club?

Primary visual: club lanes ordered from longest to shortest, each showing:

- median carry from centre strikes;
- central 50–80% of results;
- all-shot median as a faint reference;
- adjacent club gap.

A compact table can contain only:

| Club | Centre-strike carry | Usual range | Gap |
|---|---:|---:|---:|

No finite counts, missing-impact columns, qualification explanations, or per-metric sample labels in the primary view.

## Data assessment

The raw archive contains **429 shots across 21 practice dates**.

At a 16 mm centre-strike radius:

| Club | Centre-strike shots | Median carry | All-shot median |
|---|---:|---:|---:|
| Driver | 32 | 235.2 yd | 226.6 yd |
| 3 Hybrid | 6 | 199.0 yd | 199.0 yd |
| 5 Iron | 28 | 178.5 yd | 177.8 yd |
| 6 Iron | 9 | 173.7 yd | 168.9 yd |
| 7 Iron | 82 | 154.6 yd | 153.4 yd |
| 8 Iron | 30 | 140.4 yd | 135.5 yd |
| 9 Iron | 18 | 140.8 yd | 140.0 yd |
| Pitching Wedge | 26 | 123.3 yd | 121.7 yd |
| 50 Wedge | 36 | 104.3 yd | 101.3 yd |

This is enough to produce a useful 7 Iron, 8 Iron, Pitching Wedge, and 50 Wedge prototype. Some clubs are too sparse for a confident gap and should visually recede instead of being explained through counts.

## Recommended redesign sequence

1. Remove exclusion and finite-sample language from all primary screens.
2. Rebuild Gapping around centre-strike lanes and adjacent gaps.
3. Add a per-club face-density view for centre strikes.
4. Make Dispersion and Gapping share one simple “All / Centre strikes” control.
5. Only then reconsider Impact as a standalone page—its coordinate grid may belong inside Gapping or Dispersion rather than duplicating navigation.

## Explicit non-goals

- No statistical improvement verdicts.
- No chat.
- No generic club-head outline pretending to be manufacturer geometry.
- No individual-shot table unless the user is actively inspecting one shot.
- No missing-data audit trail on primary pages.
