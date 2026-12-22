"""Build a synthetic ShotLedger database for manual/live testing.

Replaces the `/tmp/shotledger-sample/shotledger.db` that earlier notes treated
as a deliverable: `/tmp` is ephemeral, so that database evaporated. This script
is committed, so the sample can always be rebuilt.

The real `data/` directory is gitignored (range sessions are history, not
source), so this is the only shareable way to get a populated app.

Usage:
    python tests/make_sample_db.py /tmp/shotledger-sample
    SHOTLEDGER_DATA_DIR=/tmp/shotledger-sample shotledger serve

The shape is deliberately awkward, matching the real database rather than a
tidy grid, so it exercises the paths a uniform fixture misses:

* sessions of very different sizes, including one-shot sessions (these make
  robust sigma undefined — the condition behind the NaN-in-JSON bug)
* a long gap between sessions, so calendar-time axes cannot assume even spacing
* clubs appearing in only some sessions, leaving holes in per-session history
* a few shots with missing impact data, like the ~6% missing in the real data
* a second report on one practice date, so history is grouped by date rather
  than by report ID
* an extreme but finite shot, retained to exercise outlier and JSON-safety paths

The values are synthetic; the real raw reports are not copied into the fixture.
See ``docs/plans/2026-12-22-fixture-research.md`` for the data-derived shape and
privacy recommendations.
"""

import argparse
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from shotledger.store import Store  # noqa: E402

# club -> (mean carry yd, carry sd, side bias yd, side sd, mean club speed mph)
CLUBS = {
    "Driver":         (248.0, 14.0,  4.0, 11.0, 98.5),
    "3 Wood":         (222.0, 12.0,  2.0,  9.0, 96.7),
    "5 Iron":         (172.0, 11.0, -1.0,  8.0, 82.1),
    "7 Iron":         (152.0,  9.0, -2.0,  7.0, 81.0),
    "8 Iron":         (138.0,  8.0, -1.5,  6.5, 74.5),
    "Pitching Wedge": (122.0,  7.0, -1.0,  6.0, 76.1),
    "50 Wedge":       ( 98.0,  6.0,  0.5,  5.5, 70.3),
}

# (date, [clubs], shots per club) — uneven on purpose, with a 6-month gap
SESSIONS = [
    ("2026-01-10", ["7 Iron", "Driver"], 12),
    ("2026-01-24", ["7 Iron"], 1),                      # one-shot session
    ("2026-07-18", ["7 Iron", "5 Iron", "50 Wedge"], 8),
    ("2026-08-02", ["Driver", "3 Wood"], 6),
    ("2026-09-15", ["7 Iron", "8 Iron", "Pitching Wedge"], 10),
    ("2026-10-01", ["50 Wedge"], 1),                    # one-shot session
    ("2026-10-13", ["7 Iron", "Driver"], 4),            # first of two reports
    ("2026-10-13", ["8 Iron", "50 Wedge"], 3),          # second report, same date
    ("2026-11-12", ["7 Iron", "5 Iron", "8 Iron", "Driver"], 9),
    ("2026-12-03", ["7 Iron", "Pitching Wedge", "50 Wedge"], 7),
]


def build(data_dir: Path, seed: int = 20261222) -> int:
    rng = random.Random(seed)
    data_dir.mkdir(parents=True, exist_ok=True)
    store = Store(data_dir / "shotledger.db")

    total = 0
    for s_index, (date, clubs, per_club) in enumerate(SESSIONS):
        report_id = f"00000000-0000-4000-8000-{s_index:012d}"
        store.upsert_report(report_id,
                            url=f"https://example.invalid/?r={report_id}",
                            session_date=date)
        rows = []
        for club in clubs:
            carry_mu, carry_sd, side_mu, side_sd, speed = CLUBS[club]
            # a slow tightening over time, so trend views have something real
            tighten = 1.0 - 0.03 * s_index
            for i in range(per_club):
                # ~6% of shots lack impact data, as in the real database
                has_impact = rng.random() > 0.06
                rows.append({
                    "report_id": report_id,
                    "shot_id": f"{report_id}-{club}-{i}".replace(" ", ""),
                    "session_date": date,
                    "shot_time": f"{10 + i // 6:02d}:{(i * 7) % 60:02d}:00",
                    "club": club,
                    "carry_yd": round(rng.gauss(carry_mu, carry_sd * tighten), 2),
                    "carry_side_yd": round(rng.gauss(side_mu, side_sd * tighten), 2),
                    "club_speed_mph": round(rng.gauss(speed, 2.0), 1),
                    "smash_factor": round(rng.gauss(1.33, 0.04), 3),
                    "impact_height": round(rng.gauss(0, 0.006), 5) if has_impact else None,
                    "impact_offset": round(rng.gauss(0, 0.009), 5) if has_impact else None,
                    "handedness": "Right",
                })
        store.append_shots(rows)
        total += len(rows)
    # Keep an extreme but finite observation: it exercises outlier handling and
    # must not be silently removed by a fixture or by a generic carry filter.
    store.append_shots([{
        "report_id": "00000000-0000-4000-8000-000000000000",
        "shot_id": "synthetic-extreme-shot",
        "session_date": "2026-01-10",
        "shot_time": "23:59:00",
        "club": "Driver",
        "carry_yd": 44.8,
        "carry_side_yd": 1.0,
        "club_speed_mph": 69.5,
        "smash_factor": 1.1,
        "impact_height": -0.002,
        "impact_offset": -0.002,
        "handedness": "Right",
    }])
    return total + 1


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("data_dir", type=Path, nargs="?",
                    default=Path("/tmp/shotledger-sample"),
                    help="where to write shotledger.db (default: %(default)s)")
    ap.add_argument("--seed", type=int, default=20261222)
    args = ap.parse_args()
    count = build(args.data_dir, args.seed)
    print(f"Wrote {count} shots across {len(SESSIONS)} sessions "
          f"to {args.data_dir / 'shotledger.db'}")
    print(f"Run: SHOTLEDGER_DATA_DIR={args.data_dir} shotledger serve")


if __name__ == "__main__":
    main()
