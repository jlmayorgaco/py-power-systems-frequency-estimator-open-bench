"""Post-hoc checks of nominal340-v1, chosen after seeing its results (#340).

``epll.csv`` asks why EPLL ends worse from a start near the tone: it crosses the
starting frequency with the initial phase of a clean 50.5 Hz tone during 3 s.
``static.csv`` compares each method with the error of a constant 50 Hz answer.
``filler.csv`` counts valid outputs equal to the nominal on records without a
frequency in the band. ``goertzel.csv`` crosses the nominal with the window.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scripts import nominal340 as study
from scripts.inventory340 import tone, trace

from openfreqbench.estimators.registry import EstimatorRegistry

OUTPUT = study.ROOT / "docs/next/evidencia/nominal340-posterior"
FS = 10_000
TONE_HZ = 50.5
STARTS_HZ = (45.0, 50.0, 55.0, 60.0, 65.0, 70.0)
PHASES = 12
WINDOWS_S = {"rmse_08_10": (0.8, 1.0), "rmse_28_30": (2.8, 3.0)}
FOLLOWED = ("SOGI_FLL", "DSOGI_FLL", "EPLL", "ANF", "TFT", "DynamicPhasor")


def epll() -> pd.DataFrame:
    """Late error of EPLL per starting frequency and initial phase."""
    rows = []
    for start in STARTS_HZ:
        for k in range(PHASES):
            phase = 2 * np.pi * k / PHASES
            wave = np.sin(2 * np.pi * TONE_HZ * np.arange(3 * FS) / FS + phase)
            estimator = EstimatorRegistry.build(
                "EPLL",
                config={"fs": float(FS), "nominal_hz": start},
            )
            values = np.array(
                [estimator.update(v, i / FS).frequency_hz for i, v in enumerate(wave)],
            )
            row = {"start_hz": start, "phase_deg": 360 * k / PHASES}
            for name, (a, b) in WINDOWS_S.items():
                error = values[round(a * FS) : round(b * FS)] - TONE_HZ
                row[name] = float(np.sqrt(np.mean(error**2)))
            rows.append(row)
    return pd.DataFrame(rows)


def static() -> pd.DataFrame:
    """RMSE of the given arm on tone/late beside a constant answer of 50 Hz."""
    p = study.protocol()
    blocks = pd.read_csv(study.OUTPUT / "blocks.csv.gz")
    late = blocks[(blocks.condition == "tone") & (blocks.window == "late")]
    shift = pd.Series(
        {
            b: abs(study.record(p, "tone", b, 340200)[1][0] - study.NOMINAL)
            for b in range(p["input"]["blocks"])
        },
    )
    rows = []
    for method in FOLLOWED:
        given = late[late.method == method].set_index("block").rmse_given
        rows.append(
            {
                "method": method,
                "constant_mean": shift.mean(),
                "constant_median": shift.median(),
                "constant_max": shift.max(),
                "given_mean": given.mean(),
                "given_median": given.median(),
                "given_max": given.max(),
                "blocks_below_constant": int((given < shift).sum()),
            },
        )
    return pd.DataFrame(rows)


def filler() -> pd.DataFrame:
    """Valid outputs bit-equal to the nominal when there is nothing to measure."""
    t = np.arange(3000) / FS
    waves = {
        "noise": np.random.default_rng([340100, 2]).normal(0, 1, t.size),
        "zeros": np.zeros(t.size),
        "tone_200_hz": np.sin(2 * np.pi * 200 * t + 0.7),
    }
    rows = []
    for method in study.methods():
        for record, wave in waves.items():
            for config in ({}, {"nominal_hz": 50.0}):
                found, _ = trace(method, wave, config)
                valid = found[:, 1] == 1
                nominal = config.get("nominal_hz", 60.0)
                rows.append(
                    {
                        "method": method,
                        "record": record,
                        "nominal_hz": nominal,
                        "valid": int(valid.sum()),
                        "valid_at_nominal": int((found[valid, 0] == nominal).sum()),
                    },
                )
    return pd.DataFrame(rows)


def goertzel() -> pd.DataFrame:
    """Last valid output of Goertzel on a clean 50.4 Hz tone per window."""
    rows = []
    for window in (512, 1024, 2048):
        row: dict[str, float] = {"window_size": window}
        for arm, config in (("omitted", {}), ("given", {"nominal_hz": 50.0})):
            found, _ = trace(
                "Goertzel",
                tone(50.4, samples=FS),
                {"window_size": window, **config},
            )
            row[f"{arm}_hz"] = found[found[:, 1] == 1, 0][-1]
        rows.append(row)
    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    for name, table in (
        ("epll", epll()),
        ("static", static()),
        ("filler", filler()),
        ("goertzel", goertzel()),
    ):
        path = args.output / f"{name}.csv"
        table.to_csv(path, index=False, float_format="%.9g", lineterminator="\n")
    summary = pd.read_csv(args.output / "epll.csv").groupby("start_hz")[list(WINDOWS_S)]
    print(summary.agg(["mean", "median", "max"]).round(4).to_string())
    print(pd.read_csv(args.output / "static.csv").round(4).to_string(index=False))


if __name__ == "__main__":
    main()
