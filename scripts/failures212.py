"""Replay every rejected tuned UKF row, preserving the original validity flag."""

import argparse
from pathlib import Path

from matplotlib.figure import Figure
import numpy as np
from scripts.kalman212 import (
    FS,
    POST,
    EstimatorRegistry,
    inputs,
    read_csv,
    rms_amplitude,
)
from scripts.reduce212 import write


def replay(study, output):
    rejected = [
        r
        for r in read_csv(study / "results.csv")
        if r["status"] != "ok" and r["arm"] == "tuned_rms" and r["method"] == "UKF"
    ]
    if not rejected:
        return
    output.mkdir(parents=True, exist_ok=True)
    records = []
    for row in rejected:
        n, s, seed = int(row["nominal"]), int(row["slope"]), int(row["seed"])
        v, ref, peak = inputs(n, s, row["noise"], seed)
        ts = np.arange(len(v)) / FS
        amplitude = rms_amplitude(v, n)
        if not records:
            fig = Figure(figsize=(10, 4.6), layout="constrained")
            ax = fig.subplots()
            ax.set_title(
                f"UKF  ·  {n} Hz  /  {s:+d} Hz/s  /  {row['noise']}  /  {seed}",
                loc="left",
                weight="bold",
            )
            ax.axhspan(40, 80, facecolor="#e5f3ed")
            ax.axvline(0.2, color="#333333", lw=1, ls=":")
            ax.plot(ts, ref, color="#172b41", lw=2.8, label="Referencia")
        for i, (q, r) in enumerate(((float(row["q"]), float(row["r"])), (1.0, 0.01))):
            model = EstimatorRegistry.build(
                "UKF",
                {"q_omega": q, "r": r, "fs": float(FS)},
            )
            result = []
            for t, x, a in zip(ts, v, amplitude, strict=True):
                model._A = float(a)
                result.append(model.update(float(x), float(t)))
            hz = np.array([item.frequency_hz for item in result])
            valid = np.array([item.valid for item in result])[POST]
            if i == 0 and valid.sum() != int(row["valid"]):
                raise ValueError("Replay changed mask count")
            if len(records) < 2:
                ax.plot(
                    ts,
                    hz,
                    color=("#ac432a", "#007d70")[i],
                    lw=1.1,
                    label=f"RMS · q = {q:g}, r = {r:g}",
                )
            records.append(
                dict(
                    nominal=n,
                    slope=s,
                    noise=row["noise"],
                    seed=seed,
                    peak_pu=peak,
                    q=q,
                    r=r,
                    valid=int(valid.sum()),
                    min_hz=float(np.min(hz[POST])),
                    max_hz=float(np.max(hz[POST])),
                ),
            )
    ax.set(xlabel="Tiempo (s)", ylabel="Frecuencia interna (Hz)", xlim=(0, 0.5))
    ax.legend(ncol=3, loc="upper right")
    ax.grid(alpha=0.18)
    ax.text(
        0.01,
        41,
        "Intervalo de aceptación 40 a 80 Hz",
        size=9,
        color="#175346",
        va="bottom",
    )
    write(output / "diagnostic.csv", records)
    for ext in ("png", "pdf"):
        fig.savefig(output / f"diagnostic.{ext}", dpi=155)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    replay(args.study, args.output)
