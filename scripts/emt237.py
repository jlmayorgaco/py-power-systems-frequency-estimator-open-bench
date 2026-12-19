"""Run the reduced coupled-line ngspice calibration and sample its terminals."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import time

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
import numpy as np
from scipy.linalg import eigh
from scipy.optimize import minimize_scalar
from scipy.signal import resample_poly

from openfreqbench.io.physical import (
    Domain,
    PhysicalMetadata,
    PhysicalRecord,
    ReferenceKind,
    save_record,
)
from openfreqbench.scenarios.ieee13_emt import (
    FS,
    LOAD,
    OFF,
    OMEGA,
    ON,
    PHASE,
    SAG,
    SOURCE_SHA256,
    STOP,
    L,
    R,
    netlist,
)


def analytic_at(t):
    rates, modes = eigh(R + np.diag(LOAD), L)
    current = np.zeros(3)
    output = np.empty((len(t), 3))
    for first, last, gain in ((0.0, ON, 1.0), (ON, OFF, SAG), (OFF, STOP, 1.0)):
        phasor = np.linalg.solve(
            R + np.diag(LOAD) + 1j * OMEGA * L,
            np.exp(1j * PHASE) * [gain, 1.0, 1.0],
        )
        steady0 = np.real(np.exp(1j * OMEGA * first) * phasor)
        initial = modes.T @ L @ (current - steady0)
        mask = (t >= first) & (t <= last)
        times = t[mask, None]
        response = (
            np.real(np.exp(1j * OMEGA * times) * phasor)
            + (np.exp(-(times - first) * rates) * initial) @ modes.T
        )
        output[mask] = response * LOAD
        steady_end = np.real(np.exp(1j * OMEGA * last) * phasor)
        current = steady_end + (modes * np.exp(-(last - first) * rates)) @ initial
    return output


def convert(raw_t, raw_v, substeps, output_hz=4800):
    """Interpolate solver steps to the declared fine grid, then zero-phase FIR decimate."""
    if substeps not in (4, 8) or output_hz not in (2400, 4800):
        raise ValueError("Unsupported sampling configuration")
    if (
        len(raw_t) < 2
        or raw_t.ndim != 1
        or raw_v.shape != (len(raw_t), 3)
        or not np.isfinite(raw_t).all()
        or not np.isfinite(raw_v).all()
        or raw_t[0] < 0
        or raw_t[0] > 1 / (FS * substeps) + 1e-12
        or np.any(np.diff(raw_t) <= 0)
    ):
        raise ValueError("Invalid solver clock or channels")
    rate = FS * substeps
    grid = np.arange(round(STOP * rate) + 1) / rate
    if raw_t[0] > 0:
        raw_t = np.r_[0.0, raw_t]
        raw_v = np.vstack((np.zeros(3), raw_v))
    if raw_t[-1] < STOP - 1e-9:
        raise ValueError("Solver stopped early")
    fine = np.column_stack([np.interp(grid, raw_t, raw_v[:, i]) for i in range(3)])
    down = rate // output_hz
    sampled = resample_poly(fine, 1, down, axis=0, padtype="line")
    t = np.arange(len(sampled)) / output_hz
    return grid, fine, t, sampled


def frequency_diagnostic(t, voltage):
    # Fit a sinusoid in settled windows. The source frequency is a proxy.
    rows = []
    for start, stop in ((0.04, 0.12), (0.22, 0.28), (0.34, 0.42)):
        mask = (t >= start) & (t < stop)
        x, y = t[mask], voltage[mask, 0]

        def residual(hz, x=x, y=y):
            phase = 2 * np.pi * hz * x
            design = np.column_stack((np.cos(phase), np.sin(phase)))
            coef = np.linalg.lstsq(design, y, rcond=None)[0]
            return float(np.mean((design @ coef - y) ** 2))

        begin = time.perf_counter()
        fit = minimize_scalar(residual, bounds=(55.0, 65.0), method="bounded")
        rows.append(
            dict(
                start_s=start,
                stop_s=stop,
                estimated_hz=float(fit.x),
                proxy_difference_hz=float(fit.x - 60),
                residual_v2=float(fit.fun),
                estimator_seconds=time.perf_counter() - begin,
            ),
        )
    return rows


def run(solver, out, output_hz=4800):
    solver = Path(solver).resolve()
    if solver.name.lower() not in ("ngspice", "ngspice.exe") or not solver.is_file():
        raise ValueError("Expected local ngspice executable")
    out.mkdir(parents=True, exist_ok=False)
    results = []
    for substeps in (4, 8):
        folder = out / f"step-{substeps}"
        folder.mkdir()
        deck = netlist(substeps)
        (folder / "case.cir").write_text(deck, encoding="ascii")
        start = time.perf_counter()
        try:
            proc = subprocess.run(
                [str(solver), "-b", "case.cir"],
                cwd=folder,
                capture_output=True,
                timeout=120,
                check=False,
            )
        except subprocess.TimeoutExpired:
            (folder / "failure.txt").write_text("ngspice timeout", encoding="utf8")
            raise
        elapsed = time.perf_counter() - start
        (folder / "solver.log").write_bytes(proc.stdout + proc.stderr)
        if proc.returncode or not (folder / "output.dat").exists():
            raise RuntimeError(f"ngspice failed; see {folder / 'solver.log'}")
        raw = np.loadtxt(folder / "output.dat")
        grid, fine, t, sampled = convert(raw[:, 0], raw[:, 1:4], substeps, output_hz)
        truth = analytic_at(grid)
        # Exclude narrow switching neighborhoods and FIR edge transients.
        keep = (grid > 0.001) & (grid < STOP - 0.001)
        for event in (ON, OFF):
            keep &= np.abs(grid - event) > 0.001
        err = fine[keep] - truth[keep]
        digest = hashlib.sha256(deck.encode("ascii")).hexdigest()
        meta = PhysicalMetadata(
            domain=Domain.ABC,
            unit="V",
            phase_convention="cosine_abc",
            magnitude="instantaneous",
            pu_base=None,
            source_revision="ieee13-line-reduction-v1",
            source_sha256=digest,
            bus_id="Line.650632/load",
            channels=("A", "B", "C"),
            clock="seconds_from_start",
            nominal_hz=60.0,
            event_times_s=(ON, OFF),
            solver_step_s=1 / (FS * substeps),
            output_cadence_s=1 / output_hz,
            resampling="linear to fine grid; zero-phase polyphase FIR decimation",
            uncertainty="step refinement and analytic voltage residual reported",
            origin="synthetic",
            reference_kind=ReferenceKind.PROXY,
            reference_source="source oscillator 60 Hz; not terminal frequency",
            transformations=(
                "ngspice load voltage",
                "linear fine grid",
                "zero-phase FIR",
            ),
        )
        record = PhysicalRecord(
            meta,
            t,
            sampled,
            np.full(len(t), 60.0),
            np.ones(len(t), dtype=bool),
            t.copy(),
        )
        digest_record = save_record(folder / "terminal.npz", record)
        np.savez_compressed(folder / "current.npz", time=t, amperes=sampled / LOAD)
        results.append(
            dict(
                substeps=substeps,
                solver_seconds=elapsed,
                deck_sha256=digest,
                source_master_sha256=SOURCE_SHA256,
                source_line="Line.650632",
                record_sha256=digest_record,
                rmse_v=float(np.sqrt(np.mean(err**2))),
                max_v=float(np.max(np.abs(err))),
                discarded=int((~keep).sum()),
                output_hz=output_hz,
                diagnostics=frequency_diagnostic(t, sampled),
                window_errors=[
                    dict(
                        start_s=a,
                        stop_s=b,
                        rmse_v=float(
                            np.sqrt(
                                np.mean(
                                    (
                                        fine[(grid >= a) & (grid < b)]
                                        - truth[(grid >= a) & (grid < b)]
                                    )
                                    ** 2,
                                ),
                            ),
                        ),
                    )
                    for a, b in ((0.04, 0.12), (0.22, 0.28), (0.34, 0.42))
                ],
            ),
        )
        fig = Figure(figsize=(9, 4))
        FigureCanvasAgg(fig)
        ax = fig.subplots()
        ax.plot(t, sampled[:, 0], label="Terminal A")
        ax.plot(t, analytic_at(t)[:, 0], "--", label="Analytic terminal A")
        ax.set(
            xlim=(ON - 0.015, ON + 0.025),
            xlabel="Absolute time (s)",
            ylabel="Voltage (V)",
        )
        ax.legend()
        fig.savefig(folder / "terminal.png")
    (out / "refinement.json").write_text(json.dumps(results, indent=2), encoding="utf8")
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--solver", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--output-hz", type=int, choices=(2400, 4800), default=4800)
    args = p.parse_args()
    print(json.dumps(run(args.solver, args.output, args.output_hz), indent=2))
