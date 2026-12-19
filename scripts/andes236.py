"""Generate ANDES 2.0.0 IEEE39 trajectories. No synthetic fallback."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np


def generate(out: Path, step=0.0078125, duration=2.0):
    import andes

    if (
        not np.isfinite(step)
        or step <= 0
        or not np.isfinite(duration)
        or duration <= 1.4
    ):
        raise ValueError("Step must be positive and duration must include all events")

    if andes.__version__ != "2.0.0":
        raise RuntimeError("ANDES 2.0.0 required")
    from openfreqbench.io.physical import (
        Domain,
        PhysicalMetadata,
        PhysicalRecord,
        ReferenceKind,
        save_record,
    )

    source = Path(andes.get_case("ieee39/ieee39_full.xlsx"))
    sha = hashlib.sha256(source.read_bytes()).hexdigest()
    if sha != "9c2048dc94201ee48ffe816de65d53831fa1f4b0e7fdf32f24c50f1017edcfe5":
        raise ValueError("ANDES IEEE39 case digest differs from the reviewed case")
    out.mkdir(parents=True, exist_ok=False)
    results = {}
    for event in ("control", "load", "trip", "fault"):
        ss = andes.load(str(source), setup=False, no_output=True)
        # The bundled case includes a scheduled toggle. Disable it in every run.
        ss.Toggle.u.v[:] = np.zeros_like(ss.Toggle.u.v)
        if event == "load":
            ss.add(
                "Alter",
                dict(
                    model="PQ",
                    dev="PQ_1",
                    src="Ppf",
                    attr="v",
                    method="*",
                    amount=1.1,
                    t=1.4,
                ),
            )
        elif event == "trip":
            ss.add("Toggle", dict(model="GENROU", dev="GENROU_1", t=1.2))
        elif event == "fault":
            ss.add("Fault", dict(bus=16, tf=1.0, tc=1.125, xf=0.1))
        if not ss.setup():
            raise RuntimeError(f"{event}: setup failed")
        ss.PFlow.run()
        if not ss.PFlow.converged:
            raise RuntimeError(f"{event}: power flow failed")
        initial = dict(voltage=float(ss.Bus.v.v[15]), angle=float(ss.Bus.a.v[15]))
        ss.PQ.config.p2p = 1.0
        ss.PQ.config.p2i = 0.0
        ss.PQ.config.p2z = 0.0
        ss.TDS.config.tstep = step
        ss.TDS.config.tf = duration
        ss.TDS.config.method = "trapezoid"
        ss.TDS.config.no_tqdm = 1
        success = ss.TDS.run()
        if not success:
            raise RuntimeError(f"{event}: TDS failed")
        t = np.asarray(ss.dae.ts.t, dtype=float)
        if (
            len(t) < 2
            or not np.isfinite(t).all()
            or t[-1] < duration - 1e-9
            or np.any(np.diff(t) < 0)
        ):
            raise RuntimeError(f"{event}: incomplete or invalid solver clock")
        y = np.asarray(ss.dae.ts.y)
        x = np.asarray(ss.dae.ts.x)
        mag = y[:, ss.Bus.v.a[15]]
        angle = y[:, ss.Bus.a.a[15]]
        speed = x[:, ss.GENROU.omega.a[1]]
        if not all(np.isfinite(a).all() for a in (t, mag, angle, speed)):
            raise RuntimeError(f"{event}: nonfinite trajectory")
        with (out / f"{event}.csv").open("w", newline="", encoding="utf8") as f:
            w = csv.writer(f)
            w.writerow(
                ["time_s", "bus16_voltage_pu", "bus16_angle_rad", "gen2_speed_pu"],
            )
            w.writerows(zip(t, mag, angle, speed, strict=True))
        # Adaptive/event insertion may produce irregular timestamps. Retain raw CSV.
        grid = np.arange(round(duration / step) + 1) * step
        grid = grid[grid <= t[-1] + 1e-10]
        phasor = np.interp(grid, t, mag) * np.exp(1j * np.interp(grid, t, angle))
        times = {"control": (), "load": (1.4,), "trip": (1.2,), "fault": (1.0, 1.125)}[
            event
        ]
        meta = PhysicalMetadata(
            domain=Domain.PHASOR,
            unit="pu",
            phase_convention="cosine_abc",
            magnitude="rms",
            pu_base=345000.0,
            source_revision="ANDES-2.0.0:ieee39_full",
            source_sha256=sha,
            bus_id="16",
            channels=("positive_sequence",),
            clock="seconds_from_start",
            nominal_hz=60.0,
            event_times_s=times,
            solver_step_s=step,
            output_cadence_s=step,
            resampling="linear magnitude and angle",
            uncertainty="Numerical simulation; no measured bus-frequency truth",
            origin="synthetic",
            reference_kind=ReferenceKind.ABSENT,
            reference_source=None,
            transformations=("ANDES positive-sequence phasor",),
        )
        save_record(out / f"{event}.npz", PhysicalRecord(meta, grid, phasor[:, None]))
        if event != "control":
            from openfreqbench.adapters.ieee39 import IEEE39_EVENTS, load_ieee39_capture

            spec = {
                "load": IEEE39_EVENTS[2],
                "trip": IEEE39_EVENTS[1],
                "fault": IEEE39_EVENTS[0],
            }[event]
            import_grid = grid
            with (out / f"{event}-import.csv").open(
                "w",
                newline="",
                encoding="utf8",
            ) as f:
                w = csv.writer(f)
                w.writerow(["time_s", "frequency_hz"])
                w.writerows(
                    zip(
                        import_grid,
                        np.interp(import_grid, t, speed) * 60.0,
                        strict=True,
                    ),
                )
            metadata = dict(
                event_id=spec.event_id,
                event_type=spec.event_type,
                seed=0,
                network="IEEE39",
                source_mode="andes_dynamic",
                fs_hz=1 / step,
                event_time_s=spec.event_time_s,
                network_version=sha,
                frequency_scope="GENROU_2 rotor speed proxy, 60 Hz base",
            )
            load_ieee39_capture(out / f"{event}-import.csv", metadata)
            (out / f"{event}-import.json").write_text(
                json.dumps(metadata, indent=2),
                encoding="utf8",
            )
        results[event] = dict(
            samples=len(t),
            initial=initial,
            initialization_ok=bool(ss.TDS.test_ok),
            final_time=float(t[-1]),
            voltage_drift=float(np.max(np.abs(mag - mag[0]))),
            angle_drift_rad=float(np.max(np.abs(angle - angle[0]))),
            speed_base_hz=float(ss.GENROU.fn.v[1]),
            speed_range_pu=[float(speed.min()), float(speed.max())],
            event_times_s=times,
        )
    (out / "manifest.json").write_text(
        json.dumps(
            dict(
                andes_version=andes.__version__,
                case=source.name,
                case_sha256=sha,
                method="trapezoid",
                step_s=step,
                duration_s=duration,
                results=results,
            ),
            indent=2,
        ),
        encoding="utf8",
    )


def compare(coarse: Path, fine: Path):
    """Compare raw trajectories on the coarse output clock."""
    result = {}
    for event in ("control", "load", "trip", "fault"):
        a = np.genfromtxt(coarse / f"{event}.csv", delimiter=",", names=True)
        b = np.genfromtxt(fine / f"{event}.csv", delimiter=",", names=True)
        for trajectory in (a, b):
            if (
                trajectory.ndim != 1
                or len(trajectory) < 2
                or not trajectory.dtype.names
                or trajectory.dtype.names[0] != "time_s"
                or any(
                    not np.isfinite(trajectory[k]).all() for k in trajectory.dtype.names
                )
                or np.any(np.diff(trajectory["time_s"]) < 0)
            ):
                raise ValueError("Invalid trajectory or solver clock")
        if a.dtype.names != b.dtype.names:
            raise ValueError("Trajectory columns differ")
        if a["time_s"][0] < b["time_s"][0] or a["time_s"][-1] > b["time_s"][-1] + 1e-10:
            raise ValueError("Refined clock does not cover coarse clock")
        result[event] = {
            key: float(
                np.max(np.abs(a[key] - np.interp(a["time_s"], b["time_s"], b[key]))),
            )
            for key in a.dtype.names[1:]
        }
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--step", type=float, default=0.0078125)
    p.add_argument("--compare", type=Path)
    args = p.parse_args()
    if args.compare:
        print(json.dumps(compare(args.output, args.compare), indent=2))
    else:
        generate(args.output, args.step)
