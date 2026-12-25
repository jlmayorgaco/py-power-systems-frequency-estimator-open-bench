"""Post-hoc tables and event-sample sensitivity for acquisition-282-v1.

Nothing here was registered. The frozen run is read, checked against the committed
manifest and never rewritten.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scripts.acquisition282 import (
    EVENT,
    Acquisition,
    Array,
    N,
    acquire,
    clock_offset,
    estimates,
    labels,
    waveform,
)
from scripts.acquisition282_report import (
    CELL,
    METHODS,
    PROTOCOL,
    Row,
    condition,
    load_protocol,
    score,
    summarize,
)
from scripts.noise225 import noise_record, phase_draw
from scripts.noise225_report import WINDOWS

from openfreqbench.io.trace_store import file_hash, new_directory

EVIDENCE = PROTOCOL.parents[1] / "evidencia/acquisition282"
VARIANTS = ("registered", "event_sample_kept")
CLOCK = (
    "jitter_1us",
    "jitter_10us",
    "drift_10ppm",
    "drift_100ppm",
    "drift_-100ppm",
    "combined",
)
TABLE_ROWS = {
    "jitter_1us": "Fluctuación 1 µs",
    "jitter_10us": "Fluctuación 10 µs",
    "drift_10ppm": "Deriva +10 ppm",
    "drift_100ppm": "Deriva +100 ppm",
    "drift_-100ppm": "Deriva −100 ppm",  # noqa: RUF001
    "clip_0.9pu": "Recorte 0,9 pu",
    "clip_0.7pu": "Recorte 0,7 pu",
    "adc_12bit": "12 bits",
    "adc_8bit": "8 bits",
    "loss_1pct_hold": "Pérdida 1 %, `hold`",
    "loss_1pct_linear": "Pérdida 1 %, `linear`",
    "repair_linear_only": "Solo retardo de `linear`",
    "gap_onset_hold": "Canal perdido 20 ms en el evento, `hold`",
    "gap_late_hold": "Canal perdido 20 ms desde +100 ms, `hold`",
    "combined": "Combinada, `hold`",
}
SHORT = {"crossing": "Cruces", "hann3c": "Hann", "ipdft": "IpDFT"}
KINDS = {"ar1": "AR(1)", "clustered": "agrupado"}
GAUSSIAN = [(f"{SHORT[m]} {f}", m, f, "gaussian") for m in METHODS for f in (50, 60)]
COLOURED = [
    (f"{SHORT[m]}, {label}", m, 60, k) for m in METHODS for k, label in KINDS.items()
]


def check_run(folder: Path) -> None:
    """Require a complete confirmation run identical to the committed one."""
    recorded = json.loads((EVIDENCE / "manifest.json").read_text(encoding="utf8"))
    found = {
        f.name: file_hash(f)
        for f in sorted(folder.iterdir())
        if f.name != "manifest.json"
    }
    if found != recorded:
        raise ValueError("The run differs from the committed manifest")


def event_shift(phase: float, nominal: float, offset_s: Array) -> Array:
    """Voltage to add so that an early event sample already sees the composite.

    Its timing error stays. Only the side of the discontinuity changes.
    """
    shift = np.zeros(N)
    tau = labels()[EVENT] + offset_s[EVENT]
    if tau < 0:
        after = 0.75 * np.sin(phase + np.pi / 4 + 2 * np.pi * nominal * tau) + 0.15
        shift[EVENT] = after - waveform("composite", phase, nominal, np.array([tau]))[0]
    return shift


def sensitivity_trial(p: Row, seed: int, block: int) -> list[Row]:
    """Score the composite clock conditions with and without the early sample."""
    identity = [seed, block]
    phase = phase_draw(identity)
    span = WINDOWS["primary"]
    rows: list[Row] = []
    for kind in p["noise_kinds"]:
        noise, _ = noise_record(kind, N, identity, snr_db=p["snr_db"])
        for nominal in p["nominal_hz"]:
            base = acquire("composite", phase, nominal, noise, Acquisition(), identity)
            y0 = estimates(base.voltage, nominal)
            for name in CLOCK:
                spec = condition(p, name)
                shift = event_shift(phase, nominal, clock_offset(spec, identity))
                for variant, added in zip(VARIANTS, (0, shift), strict=True):
                    record = acquire(
                        "composite",
                        phase,
                        nominal,
                        noise + added,
                        spec,
                        identity,
                    )
                    y = estimates(record.voltage, nominal)
                    rows += [
                        dict(
                            block=block,
                            nominal_hz=nominal,
                            severity="composite",
                            noise=kind,
                            condition=name,
                            method=m,
                            window=variant,
                            early=bool(shift.any()),
                        )
                        | score(y[m], y0[m], base.reference_hz, span, p["min_support"])
                        for m in METHODS
                    ]
    return rows


def sensitivity(p: Row, seed: int, workers: int, blocks: int) -> pd.DataFrame:
    """One row per cell. The registered variant must equal the frozen table."""
    task = partial(sensitivity_trial, p, seed)
    if workers == 1:
        parts = [task(b) for b in range(blocks)]
    else:
        with ProcessPoolExecutor(workers) as pool:
            parts = list(pool.map(task, range(blocks)))
    trials = pd.DataFrame([row for part in parts for row in part])
    early = trials[trials.window == VARIANTS[0]].groupby(CELL, sort=False).early.sum()
    # summarize() groups by "window", which carries the variant here.
    cells = summarize(trials, p, blocks).set_index([*CELL, "window"])
    columns = ["change_rms", "change_rms_lo", "change_rms_hi"]
    first, second = (cells.xs(v, level="window")[columns] for v in VARIANTS)
    table = first.join(second.add_suffix("_kept"))
    table.insert(0, "early_blocks", early)
    table["reduction"] = 1 - table.change_rms_kept / table.change_rms
    return table.reset_index()


def spread(trials: pd.DataFrame) -> pd.DataFrame:
    """Block median and maximum beside the registered mean, primary window."""
    rows = []
    part = trials[(trials.window == "primary") & (trials.condition != "baseline")]
    for key, cell in part.groupby(CELL, sort=False):
        if not cell.eligible.all():
            continue
        x = cell.set_index("block").change_rms
        worst = x.idxmax()
        base = cell.set_index("block").rmse_baseline
        rows.append(
            dict(zip(CELL, key, strict=True))
            | dict(
                change_rms_mean=x.mean(),
                change_rms_median=x.median(),
                change_rms_max=x.max(),
                max_block=worst,
                change_rms_mean_without_max=x.drop(worst).mean(),
                rmse_baseline_median=base.median(),
                rmse_baseline_max=base.max(),
                rmse_baseline_max_block=base.idxmax(),
            ),
        )
    return pd.DataFrame(rows)


def spanish(hz: float) -> str:
    """Three significant digits in mHz with a decimal comma."""
    x = 1e3 * hz
    if x == 0:
        return "0"
    if x >= 100:
        return f"{x:,.0f}".replace(",", " ")
    digits = 2 if x < 10 else 1
    return f"{x:.{digits}f}".replace(".", ",")


def markdown(
    primary: pd.DataFrame,
    severity: str,
    columns: list[tuple[str, str, int, str]],
) -> str:
    """Render change_rms with one column per (label, method, nominal, noise)."""
    cells = primary.set_index(CELL).change_rms
    lines = [
        "| Condición | " + " | ".join(c[0] for c in columns) + " |",
        "| --- |" + " ---: |" * len(columns),
    ]
    for name, label in TABLE_ROWS.items():
        values = [spanish(cells[f, severity, k, name, m]) for _, m, f, k in columns]
        lines.append(f"| {label} | " + " | ".join(values) + " |")
    return "\n".join(lines)


def tables(primary: pd.DataFrame) -> str:
    """Results tables for both signals and the three noises."""
    text = ["RMS del cambio en la ventana principal, media de 60 bloques, en mHz.\n"]
    for severity, name in (("ramp", "Rampa"), ("composite", "Evento compuesto")):
        text += [
            f"{name}, ruido gaussiano\n",
            markdown(primary, severity, GAUSSIAN) + "\n",
            f"{name}, 60 Hz, ruido AR(1) y agrupado\n",
            markdown(primary, severity, COLOURED) + "\n",
        ]
    return "\n".join(text)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True, help="confirmation run")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    p = load_protocol()
    check_run(args.run)
    print("Run identical to the committed manifest")
    primary = pd.read_csv(EVIDENCE / "primary.csv")
    table = sensitivity(p, p["confirmation_seed"], args.workers, p["blocks"])
    frozen = primary.set_index(CELL).change_rms
    found = table.set_index(CELL).change_rms
    # The frozen table keeps six significant digits.
    np.testing.assert_allclose(found, frozen.loc[found.index], rtol=1e-5)
    blocks = spread(pd.read_csv(args.run / "trials.csv.gz"))
    with new_directory(args.output) as stage:
        for name, frame in (("event_sample.csv", table), ("spread.csv", blocks)):
            frame.to_csv(
                stage / name,
                index=False,
                float_format="%.6g",
                lineterminator="\n",
            )
        (stage / "tables.md").write_bytes(tables(primary).encode("utf8"))


if __name__ == "__main__":
    main()
