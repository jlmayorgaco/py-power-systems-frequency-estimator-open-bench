"""Measure and compare the same paired IBR trial on separate CI runners."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from hashlib import sha256
import json
import math
from pathlib import Path
import platform
import re
from time import perf_counter_ns
from typing import Any

import psutil

from openfreqbench.application.paired import EventCase, run_paired
from openfreqbench.core.seed_schedule import SeedSchedule
from openfreqbench.io.recipes import load_recipe
from openfreqbench.profiling.complexity_machine import (
    calibration_throughput,
    normalize_tte_by_throughput_ns,
    normalize_tte_ns,
)
from openfreqbench.runners.paired import registered_method
from openfreqbench.scenarios.g4.ibr_fault_v1 import IbrFaultV1

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "examples" / "paired_ibr.yaml"
METHODS = ("ZeroCrossing", "EKF_Freq")
CALIBRATION_SCHEMA = "ofb-stationary-throughput-v1"


def _clock_mhz() -> float | None:
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        match = re.search(
            r"^cpu MHz\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*$",
            cpuinfo.read_text(),
            re.M,
        )
        if match:
            value = float(match.group(1))
            if value > 0:
                return value
    try:
        value = psutil.cpu_freq().current
    except (AttributeError, OSError, RuntimeError):
        return None
    return float(value) if value and value > 0 else None


def _profile() -> dict[str, Any]:
    physical = psutil.cpu_count(logical=False)
    return {
        "os": platform.system(),
        "python": platform.python_version(),
        "cpu": {
            "model": platform.processor() or platform.machine(),
            "logical": psutil.cpu_count(logical=True),
            "physical": physical,
        },
        "ram_bytes": int(psutil.virtual_memory().total),
        "cpu_clock_mhz": _clock_mhz(),
    }


def _source(scenario: IbrFaultV1, label: str) -> Callable[[int], EventCase]:
    def build(seed: int) -> EventCase:
        state = scenario.set_montecarlo_tuning({"seed": seed}).build().state
        return EventCase(
            scenario_id=label,
            seed=seed,
            fs_hz=state.fs_hz,
            nominal_hz=state.f_nom_hz,
            event_s=state.schema["event_s"],
            t_s=state.t,
            v_pu=state.v[:, 0],
            reference_hz=state.f_true,
        )

    return build


def measure(output: Path) -> None:
    if platform.system() != "Linux":
        raise RuntimeError("machine trial measurement requires Linux")
    suite_bytes = SUITE.read_bytes()
    durations: dict[str, dict[str, list[int]]] = {
        phase: {name: [] for name in METHODS} for phase in ("ibr", "calibration")
    }
    phase = "ibr"

    @contextmanager
    def timed(method: str, _seed: int) -> Iterator[None]:
        start = perf_counter_ns()
        yield
        durations[phase][method].append(perf_counter_ns() - start)

    plan = load_recipe(SUITE, engine="python", workers=1, runs=24)
    seeds = tuple(plan.seeds)
    calibration_seeds = tuple(SeedSchedule(plan.master_seed + 1, len(seeds)).seeds())
    if set(seeds) & set(calibration_seeds):
        raise ValueError("calibration and IBR seeds must be disjoint")
    scenario = IbrFaultV1.from_parameters(dict(plan.parameters))
    calibration = IbrFaultV1.from_parameters(
        {
            **dict(plan.parameters),
            "rocof_hz_s": 0.0,
            "sag_pu": 1.0,
            "phase_jump_rad": 0.0,
            "dc_pu": 0.0,
        },
    )
    sources = {
        "ibr": _source(scenario, scenario.scenario_id),
        "calibration": _source(calibration, "stationary-60hz-v1"),
    }
    for index, (test_seed, calibration_seed) in enumerate(
        zip(seeds, calibration_seeds, strict=True),
    ):
        order = ("calibration", "ibr") if index % 2 == 0 else ("ibr", "calibration")
        names = METHODS if index % 2 == 0 else METHODS[::-1]
        for phase in order:
            seed = test_seed if phase == "ibr" else calibration_seed
            list(
                run_paired(
                    sources[phase],
                    [registered_method(name) for name in names],
                    [seed],
                    measure=timed,
                ),
            )
    if any(len(rows) != 24 for group in durations.values() for rows in group.values()):
        raise RuntimeError("trial did not produce 24 timings per method")
    samples = round(scenario.fs_hz * scenario.duration_s)
    rates = {
        name: float(calibration_throughput(samples, durations["calibration"][name]))
        for name in METHODS
    }
    record = {
        "schema": "ofb-machine-trial-v1",
        "suite_sha256": sha256(suite_bytes).hexdigest(),
        "suite": "examples/paired_ibr.yaml",
        "workers": 1,
        "realizations": len(seeds),
        "seeds": list(seeds),
        "methods": list(METHODS),
        "machine": _profile(),
        "tte_ns": durations["ibr"],
        "calibration": {
            "schema": CALIBRATION_SCHEMA,
            "seeds": list(calibration_seeds),
            "samples_per_run": samples,
            "frequency_hz": scenario.nominal_hz,
            "noise_std_pu": scenario.noise_std_pu,
            "tte_ns": durations["calibration"],
            "samples_per_s": rates,
            "order": "alternating phase and method order per realization",
        },
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf8") as stream:
        json.dump(record, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def _calibration(record: dict[str, Any]) -> dict[str, Any] | None:
    calibration = record.get("calibration")
    if calibration is None:
        return None
    if (
        not isinstance(calibration, dict)
        or calibration.get("schema") != CALIBRATION_SCHEMA
    ):
        raise ValueError("invalid calibration schema")
    frequency, noise = calibration.get("frequency_hz"), calibration.get("noise_std_pu")
    if (
        type(frequency) not in (int, float)
        or frequency != 60
        or not isinstance(noise, int | float)
        or isinstance(noise, bool)
        or not math.isfinite(noise)
        or noise <= 0
        or calibration.get("order")
        != "alternating phase and method order per realization"
    ):
        raise ValueError("invalid stationary calibration description")
    seeds = calibration.get("seeds")
    if (
        not isinstance(seeds, list)
        or len(seeds) != record["realizations"]
        or any(type(s) is not int or s < 0 for s in seeds)
        or len(set(seeds)) != len(seeds)
        or set(seeds) & set(record["seeds"])
    ):
        raise ValueError("invalid or overlapping calibration seeds")
    rates = {}
    samples = calibration.get("samples_per_run")
    if type(samples) is not int or samples <= 0:
        raise ValueError("invalid calibration sample count")
    for method in record["methods"]:
        times = calibration.get("tte_ns", {}).get(method)
        if not isinstance(times, list) or len(times) != len(seeds):
            raise ValueError(f"invalid calibration observations for {method}")
        rates[method] = calibration_throughput(samples, times)
    return {"metadata": calibration, "rates": rates}


def compare(source_path: Path, reference_path: Path, output: Path) -> None:
    source, reference = (
        json.loads(source_path.read_text()),
        json.loads(
            reference_path.read_text(),
        ),
    )
    for record in (source, reference):
        if record.get("schema") != "ofb-machine-trial-v1":
            raise ValueError("unsupported machine trial schema")
    fields = ("suite_sha256", "suite", "workers", "realizations", "seeds", "methods")
    if any(source.get(key) != reference.get(key) for key in fields):
        raise ValueError("machine trials have incompatible workload metadata")
    methods, seeds = source["methods"], source["seeds"]
    if (
        not isinstance(methods, list)
        or not methods
        or any(type(m) is not str or not m for m in methods)
        or len(set(methods)) != len(methods)
        or not isinstance(seeds, list)
        or not seeds
        or any(type(seed) is not int or seed < 0 for seed in seeds)
        or len(set(seeds)) != len(seeds)
        or len(seeds) != source["realizations"]
    ):
        raise ValueError("Invalid or duplicate machine workload identifiers")
    ca, cb = _calibration(source), _calibration(reference)
    if ca is not None and cb is not None:
        keys = (
            "schema",
            "seeds",
            "samples_per_run",
            "frequency_hz",
            "noise_std_pu",
            "order",
        )
        if any(ca["metadata"].get(key) != cb["metadata"].get(key) for key in keys):
            raise ValueError("machine trials have incompatible calibration metadata")
    rows: dict[str, Any] = {}
    calibrated: dict[str, Any] = {}
    for method in source["methods"]:
        a, b = source["tte_ns"].get(method), reference["tte_ns"].get(method)
        if (
            not isinstance(a, list)
            or not isinstance(b, list)
            or len(a) != source["realizations"]
            or len(b) != source["realizations"]
        ):
            raise ValueError(f"invalid TTE observations for {method}")
        if any(type(v) is not int or v <= 0 for v in [*a, *b]):
            raise ValueError(f"invalid TTE observations for {method}")
        mean_a, mean_b = round(sum(a) / len(a)), round(sum(b) / len(b))
        if ca is None or cb is None:
            calibrated[method] = {
                "status": "inconclusive",
                "reason": "calibration unavailable",
            }
        else:
            correction = normalize_tte_by_throughput_ns(
                mean_a,
                ca["rates"][method],
                cb["rates"][method],
            )
            corrected = correction["normalized_tte_ns"]
            assert isinstance(corrected, int)
            calibrated[method] = {
                "status": "pass" if abs(corrected - mean_b) * 10 <= mean_b else "fail",
                "source_mean_ns": mean_a,
                "reference_mean_ns": mean_b,
                "normalized_source": correction,
                "relative_delta": (corrected - mean_b) / mean_b,
                "tolerance": 0.10,
            }
        try:
            normalized = normalize_tte_ns(
                mean_a,
                source["machine"],
                reference["machine"],
                basis="cpu_clock_mhz",
            )
        except ValueError:
            rows[method] = {
                "status": "inconclusive",
                "reason": "explicit CPU clock unavailable",
            }
            continue
        normalized_ns = normalized["normalized_tte_ns"]
        assert isinstance(normalized_ns, int)
        delta = (normalized_ns - mean_b) / mean_b
        within_tolerance = abs(normalized_ns - mean_b) * 10 <= mean_b
        rows[method] = {
            "status": "pass" if within_tolerance else "fail",
            "source_mean_ns": mean_a,
            "reference_mean_ns": mean_b,
            "normalized_source": normalized,
            "relative_delta": delta,
            "tolerance": 0.10,
        }
    statuses = [row["status"] for row in calibrated.values()]
    verdict = (
        "fail"
        if "fail" in statuses
        else "inconclusive" if not statuses or "inconclusive" in statuses else "pass"
    )
    result = {
        "schema": "ofb-machine-trial-comparison-v1",
        "basis": "cpu_clock_mhz",
        "methods": rows,
        "calibration": {
            "basis": "stationary_calibration_throughput",
            "status": verdict,
            "methods": calibrated,
        },
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf8") as stream:
        json.dump(result, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    measure_parser = commands.add_parser("measure")
    measure_parser.add_argument("--output", type=Path, required=True)
    compare_parser = commands.add_parser("compare")
    compare_parser.add_argument("--source", type=Path, required=True)
    compare_parser.add_argument("--reference", type=Path, required=True)
    compare_parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "measure":
        measure(args.output)
    else:
        compare(args.source, args.reference, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
