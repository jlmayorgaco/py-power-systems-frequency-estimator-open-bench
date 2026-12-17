"""Compare reduced line voltages across two solvers and characterize frequency excursions."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from threadpoolctl import threadpool_limits

from openfreqbench.adapters.ngspice import solve
from openfreqbench.application.identity import array_id
from openfreqbench.application.matrix import DEFAULT_WEIGHTS, Row, _predict
from openfreqbench.io.trace_store import file_hash, new_directory, write_json
from openfreqbench.scenarios.ieee13_emt import (
    F0,
    FS,
    LOAD,
    OFF,
    ON,
    SAG,
    SOURCE_SHA256,
    STOP,
    Array,
    analytic,
)

SOURCE = "source/Version8/Distrib/IEEETestCases/13Bus/IEEE13Nodeckt.dss"
PEAK_TOL = 5e-5
RMS_TOL = 5e-6


def compare_voltages(exact: Array, coarse: Array, fine: Array) -> Row:
    """Require absolute agreement and RMS convergence separately for each phase."""
    if any(
        y.shape != (round(FS * STOP) + 1, 3) or not np.isfinite(y).all()
        for y in (exact, coarse, fine)
    ):
        raise ValueError("Expected three finite phase voltages over the full time grid")
    rms4 = np.sqrt(np.mean((coarse - exact) ** 2, axis=0))
    rms8 = np.sqrt(np.mean((fine - exact) ** 2, axis=0))
    peak4 = np.max(np.abs(coarse - exact), axis=0)
    peak8 = np.max(np.abs(fine - exact), axis=0)
    if np.any(rms8 > RMS_TOL) or np.any(peak8 > PEAK_TOL) or np.any(rms8 >= rms4):
        raise ValueError(
            f"Failed voltage agreement or refinement check. RMS {rms4} to {rms8}, peak {peak8}",
        )
    return dict(
        coarse_rms_pu=rms4.tolist(),
        fine_rms_pu=rms8.tolist(),
        coarse_peak_pu=peak4.tolist(),
        fine_peak_pu=peak8.tolist(),
        fine_peak_limit_pu=PEAK_TOL,
        fine_rms_limit_pu=RMS_TOL,
    )


def excursions(t: Array, phase_a: Array) -> tuple[list[Row], Array]:
    results = []
    estimates = []
    for method in ("DynamicPhasor", "TFT", "ZeroCrossing"):
        row, y = _predict(method, t, phase_a, FS, F0, DEFAULT_WEIGHTS)
        estimates.append(y)
        windows = []
        for first, last in [(0.1, ON), (ON, OFF), (OFF, 0.4)]:
            expected = (t >= first) & (t < last)
            valid = expected & np.isfinite(y)
            delta = np.abs(y[valid] - F0)
            windows.append(
                dict(
                    start_s=first,
                    stop_s=last,
                    expected=int(expected.sum()),
                    valid=int(valid.sum()),
                    max_abs_departure_from_source_hz=(
                        float(delta.max()) if delta.size else None
                    ),
                ),
            )
        results.append(dict(**row, windows=windows))
    return results, np.column_stack(estimates)


def benchmark(feeder: Path, ngspice: Path, output: Path) -> Row:
    if file_hash(feeder / SOURCE) != SOURCE_SHA256:
        raise ValueError(
            "Unexpected feeder digest. Rebuild the pinned IEEE 13-node fixture.",
        )
    with new_directory(output) as stage, threadpool_limits(limits=1):
        t, exact = analytic()
        coarse, version = solve(ngspice, 4, stage)
        fine, version2 = solve(ngspice, 8, stage)
        if version != version2:
            raise ValueError("Solver changed between runs")
        errors = compare_voltages(exact, coarse, fine)
        rows, y = excursions(t, fine[:, 0])
        np.savetxt(
            stage / "voltages.csv",
            np.column_stack([t, fine, exact, coarse]),
            delimiter=",",
            header="time_s,a_pu,b_pu,c_pu,exact_a_pu,exact_b_pu,exact_c_pu,coarse_a_pu,coarse_b_pu,coarse_c_pu",
            comments="",
        )
        np.savetxt(
            stage / "estimates.csv",
            np.column_stack([t, y]),
            delimiter=",",
            header="time_s,DynamicPhasor_hz,TFT_hz,ZeroCrossing_hz",
            comments="",
        )
        summary = dict(
            schema="ofb-ieee13-line-emt-v1",
            source_sha256=SOURCE_SHA256,
            scope="Line.650632 series RL only. Test terminations and phase A sag. The 60 Hz source is not a local frequency reference.",
            nominal_hz=F0,
            sampling_hz=FS,
            load_ohm=LOAD.tolist(),
            sag_pu=SAG,
            on_s=ON,
            off_s=OFF,
            solver=f"ngspice-{version}",
            solver_sha256=file_hash(ngspice),
            max_step_s=[1 / (4 * FS), 1 / (8 * FS)],
            comparison=errors,
            phase_a_sha256=array_id(fine[:, 0]),
            estimators=rows,
            files={p.name: file_hash(p) for p in sorted(stage.iterdir())},
        )
        write_json(stage / "summary.json", summary)
    return summary
