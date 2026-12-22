# What to build next, and how to tell if it works

Review baseline: `a025b68`, 2026-12-22. The private `data/shotledger.db` was
not present in this checkout. The 425-shot measurements in the [prior audit](2026-12-22-roadmap-deep-analysis.md)
are historical evidence; the gapping counts below were independently checked
on the committed 40-shot report. The synthetic database generator is useful for
testing dates and missing measurements, not for validating a golfer's fit.

Follow-up: [Which average to show, and how to benchmark a 100–105 mph driver](2026-12-22-carry-and-speed-benchmarks.md) compares the USGA, TrackMan, Shot Scope and Arccos methods with the data available to ShotLedger.

## 1. Fix the meaning of the dispersion overlays before adding another chart

`dispersion.aim_zone` assigns the side and carry standard deviations to the
“68%” semi-axes and doubles them for “95%”. Those percentages describe intervals
**on one normally distributed axis**. Even for two independent normal axes with
known means and variances, joint ellipse coverage is `1 − exp(−k²/2)`: **39.3%**
at `k=1`, **86.5%** at `k=2` ([concentration ellipse derivation](https://praat.org/manual/concentration_ellipse.html)).
The landing map also uses a robust side centre with raw spreads. Neither map
estimates the share of future shots that will clear a hazard.

Keep the shipped shapes and equal axis scale. Label them **1σ / 2σ per-axis
spread** in map controls, trace legends, tables, glossary, gap labels and README;
replace “worst case” with a description of the actual 2σ distance. Preserve API
keys, query values and saved preferences for compatibility; document the legacy
names. Check both maps, single-shot clubs and existing toggle tests (some pin
the old trace names). If golfers actually want containment, specify that as a
separate feature: measured in-sample fraction or a fitted joint model, with its
centre, assumptions and validation named explicitly.

## 2. Make carry by club the first new visualization (item 4)

The decision is “what does this club usually carry, and what did I actually hit?”
Keep every finite carry visible. [Weissgerber et al.](https://doi.org/10.1371/journal.pbio.1002128)
show why individual observations matter with small groups; they do not establish
a magic sample size. Use 5 and 20 as **display choices**, not confidence levels.
Proposed lanes: 1–4, dots with observed range; 5–19, also show Typical carry;
20+, add the p20–p80 band. Explain the missing band in the caption. Keep the
existing table statistic at all sample sizes, with its existing small-n note.

Build the finite-carry summary in `stats.py`, then consume it in
`figures.distance_box` and the Overview/Report captions. `club_stats.shots` counts
rows; do not redefine it to count finite carries. Label lanes with the latter
count. Compute quantiles before rounding; preserve `middle_60` as a trimmed mean.
Test 0/1/4/5/19/20 finite values, ties and a missing carry. For 1…20 yd, expect
p20=4.8, p80=16.2, Typical carry=10.5. Verify chart/table agreement, strict JSON
and narrow-screen readability without hover. Ask a golfer to read the typical
and longest carry for one club; both answers should be available from the page.

## 3. Validate the gapping question before fitting the page (item 10)

The earlier audit compared an **8 mm square** plus speed/smash cuts, then chose
a **16 mm radius**. Its reported 5- and 18-yard gaps are not results for the new
default. The [original golf-ball study](https://nhsjs.com/2026/structural-differences-in-commercial-golf-balls-and-their-effect-on-launch-monitor-performance-with-a-driver-and-seven-iron/)
explicitly chose impact location *rather than* smash to avoid selecting on ball
performance. Near-centre contact and near-centre **high-efficiency** contact
answer different questions. Compare their counts and mean carries side by side
in the archive review; do not choose whichever makes the bag most evenly spaced.

The [current build contract](2026-12-22-well-struck-gapping-design.md#current-build-contract)
specifies calibration, units, missing values, adjacency and a public fixture
oracle. At 16 mm, 34 of 40 fixture shots are near centre; adding speed and smash
gates reduced that to 11. Use the 34 to describe contact and resulting flight;
validate against remembered strikes rather than treating speed as quality.
Implement calculation → API → page
from one result, then exercise all/latest/bounded dates and hide/unhide.

## 4. Make Trends descriptive at the current coverage (item 6)

Shots in one practice session share conditions. A bootstrap that independently
draws shots treats one 80-shot visit like 80 independent visits. It can produce
a precise-looking verdict from a single day. [Saravanan et al.](https://pmc.ncbi.nlm.nih.gov/articles/PMC7906290/)
explain why the resampling unit and weighting must follow the question in nested
data. That principle applies here; their study does not supply a golf-specific
minimum number of sessions.

First move the per-club rolling view to Trends. `dispersion.rolling` smooths
radial deviations from a moving centre; it is **not robust σ**. Label it in yd
or % of rolling carry. Preserve warm-up nulls; show dates and breaks across
long absences. For comparisons, accept two disjoint date ranges and show the
same per-club metric, shot count and distinct practice dates on each side.
Use absolute yard deltas if a percentage baseline is zero; show unavailable
if spread cannot be estimated. `club_history` groups by date, not report ID:
say “practice dates” unless the unit changes. Do not turn observed change into
an improvement verdict. Only retire duplicated Dispersion panels once the new
page covers their useful readings; preserve API consumers.

Release check: compare two single-date periods, one with many shots. More shots
must not unlock a confidence badge. Check two reports on one date, a long gap,
a club present in only one period, and a deterministic order for timestamp ties.
Reopen inference only with multi-date validation of a date-blocked method for a
defined target (typical shot versus typical practice day).

## 5. Release the impact points before the density layer (item 9)

[TrackMan's offset](https://support.trackmangolf.com/hc/en-us/articles/39724554752155-Parameters-Impact-Offset-Tee-to-Green)
and [height](https://support.trackmangolf.com/hc/en-us/articles/39724519074843-Parameters-Impact-Height-Tee-to-Green)
definitions describe heel/toe and high/low relative to face centre. The parser
copies both fields unchanged. Share the finite coordinate-pair and metre-to-mm
conversion with Gapping; zero is a valid coordinate, a missing value is not.
Verify one known toe/high strike against its report before signing off the
face orientation. Keep a fixed heel-to-toe view; label the convention explicitly.

Show usable/visible counts, points, centroid and mean **individual** radial miss
first. Two opposite 10 mm strikes should average to a centre at zero but a mean
miss of 10 mm. Only then add smoothing. Start with dots alone below 20 usable
points; keep them available above it. Label colour as relative density within
this selection. Test identical points, off-face points (count, don't move them
to the edge), missing axes and resizing. Check the packaged assets from an
installed build and compare dots against labels in an actual browser.

## 6. Gate chat on an answer a golfer can verify (item 7)

Tool-call emission alone is insufficient. Against the intended local endpoint,
ask “What was my typical 7-iron carry in this period?” using a synthetic store.
Check the validated club and bounds, run one allowlisted read-only statistic,
return its result, and compare the final answer with the scoped dashboard
(yards, n, dates and Middle 60 definition). Repeat with an empty scope, invalid
arguments, timeout and repeated tool requests; cap turns and return an explicit
unavailable state. Do not send raw reports when a club summary answers the
question. Record the tested model/server configuration. Defer the chat UI until
that round trip works; no endpoint result is claimed by this review.
