# Which average to show, and how to benchmark a 100–105 mph driver

## 1. Choose the statistic by the question

| Golfer's question | ShotLedger statistic | Industry comparison |
|---|---|---|
| What was the average outcome, misses included? | Arithmetic **mean** of visible shots with finite carry. “Average” and “mean” refer to the same calculation here. | Shot Scope distinguishes [Average from Performance Average](https://shotscope.com/assets/Shot-Scope-Data-Booklet-low-res-1.pdf). Real misses belong in the former. |
| What did a typical swing produce? | **Median** (p50): the middle ordered carry, averaging the two central values for even n. Useful when a few mishits pull the mean down. | The [USGA's 627-golfer TrackMan study](https://www.usga.org/content/dam/usga/images/course-care/GolferExperience/DI_Golfer_Performance_Measurement%202023%20Update.pdf), §2, defined ability as the median of seven distances and capability as the mean of the longest two. The method transfers; their total-distance yardages are not carry targets. |
| What stock carry should I put on my bag chart? | Retain **Typical carry (Middle 60)**: remove `floor(0.2 × n)` shortest and longest carries per tail, then average the rest. The p20–p80 **range** answers a separate spread question. | [TrackMan TPS Map My Bag](https://www.trackman.com/blog/know-your-numbers-introducing-map-my-bag-in-tps-10-1) describes a rolling 30-shot average; its [guide](https://support.trackmangolf.com/hc/en-us/articles/36700316788891-TPS-Introduction-to-Map-My-Bag) separates warm-up and recommends 30, minimum six. Neither source specifies ShotLedger's trim formula. |
| What distance did good contact produce? | **Mean qualifying carry** with qualifying/visible counts, selection criteria and median of the same subset. Keep it separate from all-shot Typical carry. | [Shot Scope P-AVG](https://v2support.shotscope.com/hc/en-us/articles/11024136418961-What-is-the-P-AVG-Performance-Average-Distance) filters mishits, intentional short shots and unusually long outcomes. [Arccos Smart Distance](https://support.arccosgolf.com/hc/en-us/articles/360036475132-What-is-Smart-Distance-Smart-Range-and-Longest) selects normal swings and adjusts for conditions. Neither is an exact comparator for raw launch-monitor carry. |

For example, five carries of **70, 145, 150, 152, 158 yd** have a mean of **135**, a median of **150**, and a Middle 60 of **149**. The 70-yard shot matters when describing what happened, even if 149 is more useful as a stock number. None of these says how often the golfer clears a 145-yard hazard: for that, count observed carries above 145 (3/5). Below five shots Middle 60 is the plain mean.

## 2. Use an observed handicap benchmark and a separate speed scenario

TrackMan Combine publishes these **driver averages by handicap**. It does not give a 100–105 mph subgroup or percentiles on these pages. The rows retain the source's population labels; choose the comparison explicitly rather than inferring it from swing speed.

| Published amateur group | Club speed | Ball speed | Smash | Launch | Spin |
|---|---:|---:|---:|---:|---:|
| Male, 10 HCP | 95 mph | 138 mph | 1.45 | 11.9° | 3,192 rpm |
| Female, 10 HCP | 83 mph | 119 mph | 1.44 | 12.4° | 3,207 rpm |
| Male, 5 HCP (speed context) | 101 mph | 147 mph | 1.45 | 11.2° | 2,987 rpm |

Sources: TrackMan on [club speed](https://www.trackman.com/blog/what-is-club-speed), [ball speed](https://www.trackman.com/blog/ball-speed), [smash](https://www.trackman.com/blog/smash-factor), [launch](https://www.trackman.com/blog/launch-angle) and [spin](https://www.trackman.com/blog/spin-rate). These are descriptions, not optimal launch conditions. The male 5- and 10-HCP rows even have the same rounded smash. Neither speed nor smash diagnoses handicap.

**At the requested speed**, ball speed equals club speed × smash on an individual shot. Holding smash fixed isolates the effect of efficiency:

| Assumed driver smash | At 100 mph | At 105 mph |
|---|---:|---:|
| 1.40 | 140 mph | 147 mph |
| 1.45 (male 10-HCP reference) | 145 mph | 152.25 mph |
| 1.50 (TrackMan's efficient-driver example) | 150 mph | 157.5 mph |

At 105 mph, going from 1.40 to 1.45 adds **5.25 mph of ball speed** without a faster swing. These are calculated examples, not measured peer ranges. Do not translate them into a carry gain without launch/spin and conditions. For a player comparison, average valid **per-shot** smash values; dividing mean ball speed by mean club speed weights faster swings more heavily. Never compare an efficiency-filtered subset to an unfiltered Combine average as if the samples were selected alike.

## 3. Compare the irons using the evidence available

The [historical archive audit](2026-12-22-roadmap-deep-analysis.md) reports **median** speeds of 98.5 mph driver, 82.0 mph 7-iron, 77.2 mph PW and 73.3 mph 50° wedge. The all-history driver median is below the requested band; it can coexist with 100–105 mph swings. Neither the archive's driver smash nor its in-band shot count was available for this review. A peak, an all-history median and a mean calculated only inside the band describe different swings.

As a reproducible check, parsing the report `ac1c6c31-ba08-4a25-bcab-f33e0e9b8362`
from the private `raw/` archive (the tests' `primary_report`, 2026-12-01) with
`parser.parse_report` gives the following for **one report, ten shots per club**.
The former `tests/fixtures/sample_report.json` was a copy of this report and has
been removed. These are sample observations, not peer benchmarks or estimates of
the full archive:

| Club | Mean / median / Middle 60 carry (yd) | Median club speed (mph) | Mean smash |
|---|---:|---:|---:|
| 7 Iron | 156.7 / 157.2 / 157.0 | 79.43 | 1.374 |
| 8 Iron | 146.0 / 147.2 / 147.0 | 77.52 | 1.334 |
| PW | 121.4 / 121.2 / 121.0 | 77.56 | 1.228 |
| 50° wedge | 107.5 / 107.9 / 107.5 | 75.00 | 1.164 |

TrackMan describes smash falling with loft and gives **near 1.25 for PW**, not a PW pass mark. The USGA study (§5, fig. 6) reports ball-speed-versus-club-speed **regression slopes** of 1.37 for 7-iron and 1.21 for PW across its recreational sample. The fits have nonzero intercepts: those slopes are **not means of per-shot smash**. They support the direction of the loft effect, not a claim that this fixture's 7-iron equals the 10-HCP norm. I did not find measured club-by-club speed and smash norms jointly matched to 10 HCP and 100–105 mph driver speed. Comparing like lofts, full swings and the player's own history is more informative than scaling every iron from driver speed.

## 4. How to apply this in ShotLedger

The [personal strike profile](2026-12-22-well-struck-gapping-design.md#current-build-contract) is the primary product question. The speed-band comparison below is optional context, not a criterion for being well struck.

- **Overview:** keep the existing `avg`, `middle` and `middle_60` values; label them “Mean carry”, “Median carry” and “Typical carry (Middle 60)”. Show finite n and date scope. Do not silently substitute median for the existing headline or describe the trim as a verified vendor algorithm.
- **Driver comparison:** load visible drivers in the requested dates. First summarize all valid swings, then repeat for inclusive **100 ≤ club speed ≤ 105 mph**. Show in-band/eligible n, practice dates, mean/median speed, ball speed and per-shot smash with valid n for each. Keep missing speed outside the eligible denominator and count it separately. If no swings qualify, show that; don't populate the player's column with the scenario calculation.
- **Gapping:** keep peer references informational. Do not discard a player's 7-iron for missing a cohort average, apply the driver's 1.45 to a wedge, or filter iron swings to 100–105 mph. For iron trends, compare like clubs and shot intent over time; full-swing and partial-wedge sessions may deserve separate summaries.
- **Acceptance checks:** retain the 70-yard miss in the all-shot mean example; include both speed-band endpoints and exclude 99.9/105.1; verify missing speed and hidden shots affect the correct counts. With 100/140 and 105/157.5 mph club/ball pairs, mean per-shot smash is 1.45, not `297.5 / 205`. Avoid percentile ranks and “above average” badges where the source provides only a group average without its distribution.
