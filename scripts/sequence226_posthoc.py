"""Post-hoc input-amplitude experiment for study 226. NOT registered.

    python -m scripts.sequence226_posthoc --workers 14
    python -m scripts.sequence226_posthoc --workers 14 --check

In ``near_zero_v1`` phase a carries 0.52 pu during the fault and the front end
delivers 0.02 pu. The third input is phase a without any front end, its fault
interval scaled to 0.02 pu before the same noise is added. If it loses track
like the front-end output does, the cause is the amplitude of the input.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np
import pandas as pd
from scripts import sequence226 as seq
from scripts.sequence226_report import FAULT, SUPPLEMENT, differences, round_trip, save

from openfreqbench.experimental.sequence_frontend import PositiveSequenceFrontEnd

METHODS = ("LKF", "IpDFT")
TABLE = SUPPLEMENT / "amplitude_blocks.csv"
SUMMARY = SUPPLEMENT / "amplitude.csv"


def trial(block: int) -> list[dict[str, Any]]:
    """Score one confirmation block on the ramp with three inputs."""
    p = seq.load_protocol()
    seed = p["confirmation_seed"]
    event = seq.event(p["cases"]["near_zero_v1"])
    noise = seq.channel_noise(p, seed, block)
    rows = []
    for nominal in p["nominal_hz"]:
        angle = seq.clearing_angle(seed, block)
        record = seq.clean_record(p, event, nominal, "ramp", angle)
        x = record.abc + noise
        front, _ = PositiveSequenceFrontEnd(p["fs"], nominal).run(x)
        scaled = record.abc[:, 0].copy()
        scaled[FAULT] *= abs(event.fault[1]) / abs(sum(event.fault))
        inputs = {
            "phase_a": x[:, 0],
            "front_end": front.real,
            "phase_a_scaled": scaled + noise[:, 0],
        }
        window = slice(*p["windows_samples"]["rec_early"])
        for method in METHODS:
            for name, v in inputs.items():
                y, _ = seq.stream(p, method, v, nominal)
                error = (y - record.reference_hz)[window]
                rows.append(
                    dict(
                        block=block,
                        nominal_hz=nominal,
                        method=method,
                        input=name,
                        rmse=float(np.sqrt(np.mean(error**2))),
                        fault_min_hz=float(y[FAULT].min()),
                        fault_samples_at_40_hz=int((y[FAULT] <= 40 + 1e-9).sum()),
                    ),
                )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        parts = list(pool.map(trial, range(60)))
    table = pd.DataFrame([row for part in parts for row in part])
    group = table.groupby(["nominal_hz", "method", "input"], sort=False)
    summary = group.agg(
        rmse_mean=("rmse", "mean"),
        rmse_median=("rmse", "median"),
        rmse_max=("rmse", "max"),
        fault_min_hz=("fault_min_hz", "min"),
        blocks_at_40_hz=("fault_samples_at_40_hz", lambda x: int((x > 0).sum())),
    ).reset_index()
    if args.check:
        with TemporaryDirectory() as temp:
            bad = [
                f"{path.name}.{text}"
                for path, fresh in ((TABLE, table), (SUMMARY, summary))
                for text in differences(
                    round_trip(fresh, Path(temp)),
                    pd.read_csv(path),
                )
            ]
        print("\n".join(bad) if bad else "post-hoc amplitude experiment reproduced")
        raise SystemExit(bool(bad))
    SUPPLEMENT.mkdir(parents=True, exist_ok=True)
    save(table, TABLE)
    save(summary, SUMMARY)
    print(summary.to_string())


if __name__ == "__main__":
    main()
