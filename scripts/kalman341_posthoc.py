"""Post-hoc split of the onset losses of kalman341-v1. Not registered.

The registered stress table compares only the shipped filter with both options
under the default noise pair. After its results were known, this script repeats
that condition with each option alone, on the same draws. It validates nothing.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import itertools
from pathlib import Path
import sys

from scripts import capture279 as base279, kalman341 as study

OUTPUT = study.ROOT / "docs/next/evidencia/kalman341-posterior/onset.csv"
Row = study.Row


def one_draw(job: tuple[int, int, int]) -> list[Row]:
    nominal, stratum, block = job
    d = study.draw(study.STRESS, stratum, block)
    v = study.signal(d, nominal, "onset")
    rows = []
    for arm in study.DEFAULT:
        config = {**study.OPTIONS[arm], "nominal_hz": float(nominal)}
        hz, valid = study.track("UKF", config, v)
        score = base279.score(hz, valid, study.truth_hz(d, nominal, "onset"))
        rows.append({"nominal": nominal, "arm": arm, "captured": score["captured"]})
    return rows


def table(workers: int) -> list[Row]:
    blocks = range(study.FEW_BLOCKS)
    jobs = list(itertools.product(study.NOMINALS, range(study.STRATA), blocks))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        rows = [row for part in pool.map(one_draw, jobs) for row in part]
    out = []
    for nominal, arm in itertools.product(study.NOMINALS, study.DEFAULT):
        hits = [
            r["captured"] for r in rows if (r["nominal"], r["arm"]) == (nominal, arm)
        ]
        out.append(
            {
                "post_hoc_nominal": nominal,
                "post_hoc_arm": arm,
                "post_hoc_trials": len(hits),
                "post_hoc_lost": hits.count(0),
            },
        )
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--check", action="store_true", help="compare without writing")
    args = parser.parse_args()
    rows = table(args.workers)
    if args.check:
        found = base279.differences(base279.read_csv(args.output), rows, 1e-6)
        print("\n".join(found) or "The table matches.")
        return int(bool(found))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    base279.write_csv(args.output, rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
