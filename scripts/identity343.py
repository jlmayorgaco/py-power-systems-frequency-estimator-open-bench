"""Compare frequencies, masks and matrix files with a Git revision (#343).

``--against REV`` runs the same work on the package stored at REV and on this
checkout, on the same machine. It covers the 40 registered methods, the opt-in
policies of IpDFT, FFTPeak and WLS, and the five files of a matrix run without
the freshness option.
"""

from __future__ import annotations

import argparse
import hashlib
from io import BytesIO
from itertools import product
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
from typing import Any

import numpy as np
from scripts import freshness278 as base

from openfreqbench.application.matrix import evaluate_matrix, plan_matrix
from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.io.matrix import export_matrix

ROOT = Path(__file__).resolve().parents[1]
BASELINE = "91e2018f2e57dc62d5c6fbf7b7869e1d3dad9d9f"
SCENARIOS = ["G1_E2_Gaussian_Noise"]
VALIDITY = ("legacy-v1", "in-band-v1")
POLICIES = {
    "IpDFT": ("interpolation_policy", ("legacy-v1", "hann-v1")),
    "FFTPeak": (
        "interpolation_policy",
        ("parabolic-magnitude-v1", "hann-three-point-v1"),
    ),
    "WLS": ("criterion_policy", ("periodogram-v1", "real-ls-v1")),
}
WINDOWS: tuple[tuple[str, dict[str, int]], ...] = (
    ("IpDFT", {"window_size": 512}),
    ("FFTPeak", {"window_size": 1024}),
    ("WLS", {"window_size": 512, "hop_size": 64}),
    ("WLS", {"window_size": 256, "hop_size": 512}),
)


def variants() -> list[tuple[str, dict[str, Any]]]:
    """Return the registered configurations of the three methods."""
    policies = [
        (method, {key: value, "validity_policy": validity})
        for method, (key, values) in POLICIES.items()
        for value, validity in product(values, VALIDITY)
    ]
    return [*policies, *WINDOWS]


def label(method: str, options: dict[str, Any]) -> str:
    return " ".join([method, *(str(value) for value in options.values())])


def variant_fingerprints() -> dict[str, str]:
    """Hash ``update()`` of every variant on clean, repaired and NaN records."""
    voltage = base.signal("ramp", 60, 1)[0]
    records = [
        voltage,
        base.lose(voltage, base.BURSTS, "hold")[0],
        base.lose(voltage, base.BURSTS, "nan")[0],
        np.zeros(3000),
    ]
    result = {}
    for method, options in variants():
        digest = hashlib.sha256()
        for record in records:
            built = EstimatorRegistry.build(
                method,
                config={"fs": float(base.FS), **options},
            )
            for i, sample in enumerate(record.tolist()):
                output = built.update(sample, i / base.FS)
                digest.update(np.float64(output.frequency_hz).tobytes())
                digest.update(bytes([bool(output.valid)]))
        result[label(method, options)] = digest.hexdigest()
    return result


def matrix_files(methods: list[str]) -> dict[str, str]:
    """Hash the files of a run whose plan does not ask for freshness."""
    plan = plan_matrix(methods, SCENARIOS, 40124, 2)
    with tempfile.TemporaryDirectory() as folder:
        output = Path(folder) / "run"
        rows = evaluate_matrix(plan, weights=Path(folder) / "absent.pt")
        export_matrix(output, plan, rows)
        return {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(output.iterdir())
        }


def work(methods: list[str]) -> dict[str, dict[str, str]]:
    return {
        "registry": base.fingerprints(),
        "variants": variant_fingerprints(),
        "matrix": matrix_files(methods),
    }


def against(revision: str, methods: list[str]) -> dict[str, int]:
    """Return how many items were compared, or raise with those that differ."""
    archive = subprocess.run(
        ["git", "archive", "--format=tar", revision, "src"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    ).stdout
    with tempfile.TemporaryDirectory() as folder:
        with tarfile.open(fileobj=BytesIO(archive)) as tar:
            tar.extractall(folder, filter="data")
        package = Path(folder) / "src"
        output = subprocess.run(
            [sys.executable, "-m", "scripts.identity343", "--work", *methods],
            cwd=ROOT,
            env={**os.environ, "PYTHONPATH": str(package)},
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    old = json.loads(output)
    if Path(old.pop("package")).resolve().is_relative_to(ROOT):
        raise RuntimeError("The comparison did not use the stored revision")
    new = work(methods)
    changed = [
        f"{part}: {key}"
        for part in new
        for key in sorted(old[part].keys() | new[part].keys())
        if old[part].get(key) != new[part].get(key)
    ]
    if changed:
        raise RuntimeError(f"Different from {revision}: {changed}")
    return {part: len(items) for part, items in new.items()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--against", metavar="REV")
    action.add_argument("--work", nargs="*", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.work is not None:
        import openfreqbench

        print(json.dumps({"package": openfreqbench.__file__, **work(args.work)}))
        return
    for part, count in against(args.against, []).items():
        print(f"{part}: {count} identical to {args.against}")


if __name__ == "__main__":
    main()
