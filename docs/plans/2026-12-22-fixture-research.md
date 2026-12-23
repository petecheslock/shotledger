# Raw-report fixture research — 2026-12-22

> **Status update (2026-12-23):** superseded on the fixture strategy by the
> raw-archive test migration. The `sample_report.json` fixture turned out to
> contain real shot ids and the real player name (only some identity fields
> had been replaced), so it was not privacy-safe and has been **deleted**, as
> has the synthetic `tests/make_sample_db.py` generator. Tests now run against
> the private `raw/` archive itself through `tests/raw_archive.py`, which
> verifies every file against `tests/raw_archive_manifest.json`
> (hashes only) and stages byte-identical copies into temp stores; the whole
> raw-backed suite skips explicitly when the archive is absent. The research
> below remains accurate as a description of the data itself.

## Source reviewed

The supplied `raw/` directory contains 23 TrackMan report JSON files. They were
read locally and left unchanged. Parsing them with the current parser produced
459 shot rows before applying the new import rule. With the rule “skip a shot
when club speed is missing or not finite,” 429 rows are importable and 30 are
skipped. The importable rows cover 23 reports and 21 practice dates, from
2025-10-17 through 2026-12-21.

This is a one-off research snapshot, not a fixture to commit. The reports contain
identity and device metadata as well as shot measurements. They should remain in
the private data directory.

## What the data says about the implementation

### Import and data quality

- The new club-speed rule removes all 30 rows with missing/invalid club speed.
  After that rule, no imported row has a missing club speed.
- Impact coordinates are present for 408 of the 429 importable rows; 21 have an
  incomplete pair. Missing impact must remain unknown, never become `(0, 0)`.
  After the speed filter, all 429 rows also have a smash-factor value, but the
  parser should continue to tolerate missing smash for other feeds.
- There are still extreme low-carry records after the speed filter, including a
  short driver shot and very short 60-wedge shots. A generic minimum-carry filter would
  discard real partial-shot/intent cases, so fixtures should preserve such rows
  and let the analysis layer make an explicit intent/outlier decision.
- Two practice dates have multiple reports. Tests must group history by
  `session_date`, not by report ID, and must have a deterministic timestamp tie
  breaker.
- Club speed is present in all rows after import, but smash and impact can still
  be missing. Do not make those fields import prerequisites.

### Contact/gapping fixture coverage

After the import rule, the main contact tiers are:

| Club | Importable shots | Impact-measured | ≤5 mm | ≤10 mm | ≤16 mm |
|---|---:|---:|---:|---:|---:|
| Driver | 70 | 69 | 7 | 17 | 32 |
| 5 Iron | 40 | 40 | 5 | 18 | 28 |
| 7 Iron | 94 | 92 | 17 | 47 | 82 |
| 8 Iron | 42 | 34 | 6 | 20 | 30 |
| Pitching Wedge | 38 | 33 | 8 | 18 | 26 |
| 50 Wedge | 48 | 45 | 6 | 23 | 36 |
| 56 Wedge | 23 | 21 | 4 | 10 | 15 |

These counts support testing all three radial tiers, provisional/reviewable
samples, missing-impact states, and adjacent gaps. They do **not** validate the
16 mm threshold as a personal definition of a good strike; that remains a
product decision requiring golfer review.

### Trends and dispersion fixture coverage

The data has a long gap, uneven club coverage, repeated reports on a date, and
clubs with only a few practice dates despite larger shot counts. A useful fixture
should include:

- a one-shot session (undefined standard deviation and JSON-safe nulls);
- multiple shots on one date and multiple reports on one date;
- a long absence between dates;
- a club present in only one period;
- missing side/carry pairs and zero rolling carry;
- extreme but finite carries, without silently deleting them.

### Carry and Impact coverage

The raw set includes driver, woods/hybrids, irons, and several wedge families,
so it can exercise family selection and club ordering. It does not include a
putter, unknown club, or left-handed player. Those cases must remain synthetic.
The raw set also contains off-centre and off-schematic-face coordinates, which
are useful for testing that points are counted and remain inspectable rather
than being moved to the face edge.

## Recommended fixture strategy

1. **Keep the existing `tests/fixtures/sample_report.json` as the small parser /
   API compatibility fixture.** It already has synthetic identity fields and is
   used throughout the suite. Add focused synthetic mutations for missing speed,
   missing impact, hidden shots, and boundary values rather than replacing it
   with a large personal archive.
2. **Add a separate, deterministic synthetic history fixture/generator** for
   multi-page app testing. It should be generated from explicit synthetic shot
   specifications, not from copying the private reports. Use the real data only
   to choose the *shape* of the fixture: uneven dates, club coverage, contact
   tiers, missing measurements, and outliers.
3. **If a data-derived fixture is desired later, use an explicit local-only
   transformation command** that reads `raw/`, selects shots, removes trajectories
   and all identity/device metadata, replaces every identifier with a synthetic
   value, and writes a new file. Do not commit the source reports or the
   unredacted output. The output should be reviewed before it is added to the
   public repository.
4. **Do not put all 429 rows in one raw report.** A compact fixture with a few
   reports per scenario will make failures easier to diagnose. Use aggregate
   assertions for the larger shape and small exact-value fixtures for boundary
   math.

## Suggested fixture files

- `sample_report.json` — existing 40-shot compatibility fixture.
- `tests/make_sample_db.py` — deterministic synthetic multi-date UI/API/integration
  shape, including repeated reports on one date and an extreme finite shot.
- Small inline test frames — exact percentile, gap, trend, impact, and JSON-safety
  boundaries; these should not depend on private raw data.

No personal raw report should be renamed `sample_report.json` or copied into the
repository merely to make a test pass.
