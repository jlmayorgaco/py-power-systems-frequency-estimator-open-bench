"""Measure and compare the same paired IBR trial on separate CI runners."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import platform
import re
from time import perf_counter_ns
from typing import Any

import psutil

from openfreqbench.io.recipes import load_recipe
from openfreqbench.profiling.complexity_machine import normalize_tte_ns
from openfreqbench.runners.paired import run_registered_pairs
from openfreqbench.scenarios.g4.ibr_fault_v1 import IbrFaultV1

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "examples" / "paired_ibr.yaml"
METHODS = ("ZeroCrossing", "EKF_Freq")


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


def measure(output: Path) -> None:
    if platform.system() != "Linux":
        raise RuntimeError("machine trial measurement requires Linux")
    suite_bytes = SUITE.read_bytes()
    durations: dict[str, list[int]] = {name: [] for name in METHODS}

    @contextmanager
    def timed(method: str, _seed: int) -> Iterator[None]:
        start = perf_counter_ns()
        yield
        durations[method].append(perf_counter_ns() - start)

    plan = load_recipe(SUITE, engine="python", workers=1, runs=24)
    seeds = tuple(plan.seeds)
    scenario = IbrFaultV1.from_parameters(dict(plan.parameters))
    list(
        run_registered_pairs(
            scenario,
            METHODS,
            master_seed=plan.master_seed,
            n_runs=len(seeds),
            measure=timed,
        ),
    )
    if any(len(rows) != 24 for rows in durations.values()):
        raise RuntimeError("trial did not produce 24 timings per method")
    record = {
        "schema": "ofb-machine-trial-v1",
        "suite_sha256": sha256(suite_bytes).hexdigest(),
        "suite": "examples/paired_ibr.yaml",
        "workers": 1,
        "realizations": len(seeds),
        "seeds": list(seeds),
        "methods": list(METHODS),
        "machine": _profile(),
        "tte_ns": durations,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf8") as stream:
        json.dump(record, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def compare(source_path: Path, reference_path: Path, output: Path) -> None:
    source, reference = json.loads(source_path.read_text()), json.loads(
        reference_path.read_text(),
    )
    for record in (source, reference):
        if record.get("schema") != "ofb-machine-trial-v1":
            raise ValueError("unsupported machine trial schema")
    fields = ("suite_sha256", "suite", "workers", "realizations", "seeds", "methods")
    if any(source.get(key) != reference.get(key) for key in fields):
        raise ValueError("machine trials have incompatible workload metadata")
    rows: dict[str, Any] = {}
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
    result = {
        "schema": "ofb-machine-trial-comparison-v1",
        "basis": "cpu_clock_mhz",
        "methods": rows,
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
