"""Export verified IEEE 13-node OpenDSS steady-state physical records."""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from openfreqbench.io.physical import (
    Domain,
    PhysicalMetadata,
    PhysicalRecord,
    ReferenceKind,
    save_record,
)

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "assets/opendss/ieee13/case.json"
REFERENCE = ROOT / "assets/opendss/ieee13/reference.csv"
MASTER = "Version8/Distrib/IEEETestCases/13Bus/IEEE13Nodeckt.dss"


def verify_source(source: Path, case: dict) -> str:
    root = source.resolve()
    for name, digest in case["files"].items():
        path = (root / name).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError(f"Missing or unsafe source: {name}")
        if sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Source digest mismatch: {name}")
    if MASTER not in case["files"]:
        raise ValueError("Master not included in verified files")
    return sha256(
        json.dumps(case["files"], sort_keys=True, separators=(",", ":")).encode(),
    ).hexdigest()


def tap_value(tap: float, minimum: float, maximum: float, steps: int) -> float:
    if (
        not all(math.isfinite(x) for x in (tap, minimum, maximum))
        or not minimum < maximum
        or not minimum <= tap <= maximum
        or steps <= 0
    ):
        raise ValueError("Tap outside regulator range")
    step = (maximum - minimum) / steps
    if not math.isclose(
        (tap - minimum) / step,
        round((tap - minimum) / step),
        abs_tol=1e-8,
    ):
        raise ValueError("Tap is not on a regulator step")
    return tap


def sequences(abc: np.ndarray) -> np.ndarray:
    """Zero, positive and negative sequence for cosine ABC phasors."""
    if np.shape(abc) != (3,):
        raise ValueError("Three ordered phases required")
    a = np.exp(2j * np.pi / 3)
    x, y, z = abc
    return np.array(
        [(x + y + z) / 3, (x + a * y + a * a * z) / 3, (x + a * a * y + a * z) / 3],
    )


def engine():
    try:
        from dss import DSS
    except ImportError as exc:
        raise RuntimeError("Install the opendss extra to run this study") from exc
    return DSS


def solve(source: Path, case: dict, tap: float, load_scale: float) -> dict:
    verify_source(source, case)
    if not math.isfinite(load_scale) or load_scale <= 0:
        raise ValueError("Load scale must be positive and finite")
    master = (source / MASTER).resolve()
    if any(c in str(master) for c in "[]\r\n"):
        raise ValueError("Unsafe DSS master path")
    dss = engine()
    context = dss.NewContext()
    context.AllowChangeDir = False
    context.AllowForms = False
    context.AllowEditor = False
    context.Text.Command = f"compile [{master}]"
    context.Text.Command = "set controlmode=off"
    context.Text.Command = f"set loadmult={load_scale:.12g}"
    circuit = context.ActiveCircuit
    transformer = circuit.Transformers
    transformer.Name = case["transformer"]
    transformer.Wdg = case["winding"]
    tap_value(
        tap,
        float(transformer.MinTap),
        float(transformer.MaxTap),
        int(transformer.NumTaps),
    )
    context.Text.Command = (
        f"edit transformer.{case['transformer']} wdg={case['winding']} tap={tap:.12g}"
    )
    circuit.Solution.Solve()
    if not circuit.Solution.Converged:
        raise RuntimeError("OpenDSS power flow did not converge")
    transformer.Name = case["transformer"]
    transformer.Wdg = case["winding"]
    if not math.isclose(float(transformer.Tap), tap, rel_tol=0, abs_tol=1e-9):
        raise RuntimeError("Requested regulator tap was not applied")
    buses = {}
    for name in circuit.AllBusNames:
        if circuit.SetActiveBus(name) < 0:
            raise RuntimeError(f"Cannot activate bus {name}")
        bus = circuit.ActiveBus
        nodes = list(map(int, bus.Nodes))
        magang = np.asarray(bus.puVmagAngle, dtype=float).reshape(-1, 2)
        if len(nodes) != len(magang) or not np.isfinite(magang).all():
            raise RuntimeError("Invalid bus phasors")
        phasors = magang[:, 0] * np.exp(1j * np.deg2rad(magang[:, 1]))
        phases = {
            str(n): [float(m), float(a)]
            for n, (m, a) in zip(nodes, magang)
            if n in (1, 2, 3)
        }
        entry = dict(base_v=float(bus.kVBase) * 1000, phases=phases)
        if all(str(i) in phases for i in (1, 2, 3)):
            ordered = np.array([phasors[nodes.index(i)] for i in (1, 2, 3)])
            seq = sequences(ordered)
            # Engine returns sequence voltages in rectangular volts.
            engine_seq = np.asarray(bus.CplxSeqVoltages).reshape(3, 2)
            engine_seq = engine_seq[:, 0] + 1j * engine_seq[:, 1]
            base = entry["base_v"]
            if base <= 0 or not np.allclose(
                seq * base,
                engine_seq,
                rtol=1e-7,
                atol=1e-5,
            ):
                raise RuntimeError(f"Sequence convention mismatch at {name}")
            entry["sequence_pu"] = [[float(z.real), float(z.imag)] for z in seq]
        buses[name.lower()] = entry
    taps = {}
    for name in transformer.AllNames:
        transformer.Name = name
        for winding in range(1, int(transformer.NumWindings) + 1):
            transformer.Wdg = winding
            taps[f"{name}:{winding}"] = float(transformer.Tap)
    caps = {}
    for name in circuit.Capacitors.AllNames:
        circuit.Capacitors.Name = name
        caps[name] = list(map(int, circuit.Capacitors.States))
    loads = {}
    for name in circuit.Loads.AllNames:
        circuit.Loads.Name = name
        loads[name] = dict(kw=float(circuit.Loads.kW), kvar=float(circuit.Loads.kvar))
    return dict(
        engine=dss.Version,
        solve_mode="snapshot",
        control_mode="off",
        solver_step_s=None,
        load_scale=load_scale,
        requested_tap=tap,
        effective_tap=float(taps[f"{case['transformer'].lower()}:{case['winding']}"]),
        buses=buses,
        transformer_taps=taps,
        capacitor_states=caps,
        loads=loads,
    )


def check_archive(states: list[dict], case: dict, reference: Path = REFERENCE) -> None:
    """Check archived independently obtained pre/post bus observations."""
    table = pd.read_csv(reference, dtype={"bus": str})
    for label, state in zip(("pre", "post"), states, strict=True):
        rows = table[table.state == label]
        if len(rows) != 3:
            raise ValueError("Expected three archived phases")
        for row in rows.itertuples():
            try:
                mag, angle = state["buses"][row.bus.lower()]["phases"][str(row.phase)]
            except KeyError as exc:
                raise ValueError("Archived phase absent") from exc
            angle_error = (angle - row.angle_deg + 180) % 360 - 180
            if abs(mag - row.voltage_pu) > 1e-4 or abs(angle_error) > 1e-4:
                raise ValueError(
                    f"Archived power-flow mismatch: {label} {row.bus}.{row.phase}",
                )


def export_phasors(output: Path, states: list[dict], case: dict, digest: str) -> None:
    for label, state in zip(("pre", "post"), states, strict=True):
        folder = output / label
        folder.mkdir()
        for bus, entry in state["buses"].items():
            channels = tuple(sorted(entry["phases"]))
            if not channels or entry["base_v"] <= 0:
                continue
            magang = np.array([entry["phases"][p] for p in channels])
            phasors = magang[:, 0] * np.exp(1j * np.deg2rad(magang[:, 1]))
            meta = PhysicalMetadata(
                domain=Domain.PHASOR,
                unit="pu",
                phase_convention="cosine_abc",
                magnitude="rms",
                pu_base=entry["base_v"],
                source_revision=case["revision"],
                source_sha256=digest,
                bus_id=bus,
                channels=channels,
                clock="seconds_from_start",
                nominal_hz=60,
                event_times_s=(),
                solver_step_s=None,
                output_cadence_s=1.0,
                resampling="Static snapshot repeated at 0 and 1 s for serialization",
                uncertainty="Steady-state model; no transient accuracy claim",
                origin="synthetic",
                reference_kind=ReferenceKind.ABSENT,
                reference_source=None,
                transformations=(
                    f"OpenDSS snapshot {label}; controls off; no dynamic time integration",
                ),
            )
            record = PhysicalRecord(
                meta,
                np.array([0.0, 1.0]),
                np.tile(phasors, (2, 1)),
            )
            save_record(folder / f"{bus}.npz", record)


def derived(output: Path, states: list[dict], case: dict, digest: str) -> None:
    """Synthetic carrier with a labeled switch, separate from solver snapshots."""
    channels = ("1", "2", "3")
    bus = case["bus"].lower()
    t = np.arange(10000, dtype=float) / 10000
    ph = []
    for state in states:
        try:
            ma = np.array([state["buses"][bus]["phases"][p] for p in channels])
        except KeyError as exc:
            raise ValueError("Derived carrier requires all three phases") from exc
        ph.append(ma[:, 0] * np.exp(1j * np.deg2rad(ma[:, 1])))
    values = np.sqrt(2) * np.real(
        np.exp(2j * np.pi * 60 * t[:, None]) * np.where(t[:, None] < 0.5, ph[0], ph[1]),
    )
    meta = PhysicalMetadata(
        domain=Domain.RECONSTRUCTED,
        unit="pu",
        phase_convention="cosine_abc",
        magnitude="instantaneous",
        pu_base=states[0]["buses"][bus]["base_v"],
        source_revision=case["revision"],
        source_sha256=digest,
        bus_id=bus,
        channels=channels,
        clock="seconds_from_start",
        nominal_hz=60,
        event_times_s=(0.5,),
        solver_step_s=None,
        output_cadence_s=0.0001,
        resampling="Analytical carrier at 10 kHz",
        uncertainty="Synthetic switch; no modeled transient",
        origin="synthetic",
        reference_kind=ReferenceKind.ABSENT,
        reference_source=None,
        transformations=(
            "RMS phasors converted to peak cosine carrier",
            "Switch at 0.5 s",
        ),
    )
    save_record(output / "derived-carrier.npz", PhysicalRecord(meta, t, values))


def run(source: Path, output: Path, tap: float, load: float, carrier: bool) -> None:
    case = json.loads(CASE.read_text(encoding="utf-8"))
    digest = verify_source(source, case)
    if output.exists():
        raise FileExistsError(output)
    # Always compare the exact archived configuration before exporting any case.
    baseline = [solve(source, case, x, 1.0) for x in case["tap_ratios"]]
    check_archive(baseline, case)
    states = [
        baseline[0],
        (
            baseline[1]
            if tap == case["tap_ratios"][1] and load == 1
            else solve(source, case, tap, load)
        ),
    ]
    output.mkdir(parents=True)
    for label, state in zip(("pre", "post"), states, strict=True):
        (output / f"{label}.json").write_text(
            json.dumps(state, indent=2, allow_nan=False),
            encoding="utf-8",
        )
    export_phasors(output, states, case, digest)
    if carrier:
        derived(output, states, case, digest)
    manifest = dict(
        schema="feeder235-v1",
        source_revision=case["revision"],
        source_digest=digest,
        source_files=case["files"],
        engine=states[0]["engine"],
        archived_reference_sha256=sha256(REFERENCE.read_bytes()).hexdigest(),
        archived_check="passed at bus 671, both taps, 1.0 load",
        control_mode="off",
        solve_mode="snapshot",
        solver_step_s=None,
        event="ordered independent snapshots; optional carrier switch at 0.5 s",
        carrier=carrier,
        state_files=["pre.json", "post.json"],
    )
    (output / "manifest.json").write_text(
        json.dumps(manifest, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--tap", type=float, default=1.025)
    parser.add_argument("--load-scale", type=float, default=1.0)
    parser.add_argument("--carrier", action="store_true")
    args = parser.parse_args()
    run(args.source, args.output, args.tap, args.load_scale, args.carrier)
