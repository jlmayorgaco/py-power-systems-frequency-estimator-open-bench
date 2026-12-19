"""Retrospective CKF kernel/profile and end-to-end matrix comparison."""

from __future__ import annotations

import argparse
import cProfile
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import pstats
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
REVISIONS = (
    "80c0a80eb127961cbd0795d1f894996470e951ad",
    "a643abc36b56cb776dc1b6c20dfa97821477b1d3",
)
SCENARIOS = ("G1_E1_1_Pure_60Hz", "G1_E2_Gaussian_Noise", "G2_E2_FreqRamp")


def worker(folder, profile):
    import numpy as np

    from openfreqbench.estimators.registry import EstimatorRegistry
    from openfreqbench.scenarios.matrix import build_case

    rows = []
    for scenario in SCENARIOS:
        case = build_case(scenario, 123, None)
        t = np.asarray(case.t).tolist()
        v = np.asarray(case.v[:, 0]).tolist()
        est = EstimatorRegistry.build("CKF", {"fs": float(case.state.fs_hz)})

        def consume(est=est, v=v, t=t):
            return [est.update(x, s) for x, s in zip(v, t, strict=True)]

        timings = []
        for _iteration in range(6 if scenario == SCENARIOS[0] else 1):
            est.reset()
            start = time.perf_counter()
            result = consume()
            timings.append(time.perf_counter() - start)
        y = np.array([r.frequency_hz for r in result])
        valid = np.array([r.valid for r in result], dtype=bool)
        if not valid.any() or not np.isfinite(y[valid]).all():
            raise ValueError("Invalid CKF output")
        np.savez(folder / (scenario + ".npz"), y=y, valid=valid)
        rows.append(
            dict(
                scenario=scenario,
                samples=len(v),
                valid=int(valid.sum()),
                input_sha256=hashlib.sha256(
                    np.asarray(v, dtype="<f8").tobytes(),
                ).hexdigest(),
                times_s=timings[1:] if scenario == SCENARIOS[0] else [],
                median_s=(
                    float(np.median(timings[1:])) if scenario == SCENARIOS[0] else None
                ),
            ),
        )
        if profile and scenario == SCENARIOS[0]:
            est.reset()
            profiler = cProfile.Profile()
            profiler.runcall(consume)
            stream = io.StringIO()
            pstats.Stats(profiler, stream=stream).strip_dirs().sort_stats(
                "cumulative",
            ).print_stats(25)
            (folder / "profile.txt").write_text(stream.getvalue(), encoding="utf8")
    (folder / "kernel.json").write_text(
        json.dumps(
            dict(
                python=platform.python_version(),
                numpy=np.__version__,
                cpu=platform.processor(),
                rows=rows,
            ),
            indent=2,
        ),
        encoding="utf8",
    )


def validate_parity(a, b):
    import numpy as np

    if a["valid"].shape != b["valid"].shape or not np.array_equal(
        a["valid"],
        b["valid"],
    ):
        raise ValueError("Validity masks differ")
    if not np.allclose(a["y"], b["y"], atol=1e-8, rtol=0, equal_nan=True):
        raise ValueError("Frequency parity failed")
    finite = np.isfinite(a["y"]) & np.isfinite(b["y"])
    return (
        float(np.max(np.abs(a["y"][finite] - b["y"][finite]))) if finite.any() else None
    )


def run(output):
    import numpy as np
    from scripts.frozen_source import export_tree

    if output.exists():
        raise FileExistsError(output)
    env = dict(
        os.environ,
        PYTHONNOUSERSITE="1",
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
        NUMEXPR_NUM_THREADS="1",
    )
    report = dict(
        revisions=[],
        parity={},
        matrix_scope="CLI startup, one CKF, three scenarios, one trial, export and verification",
        threads=1,
        seed=123,
        kernel_scope="update loop including output objects; five warmed tone runs",
    )
    with tempfile.TemporaryDirectory(prefix="ofb-profile203-") as temp:
        work = Path(temp)
        for i, revision in enumerate(REVISIONS):
            tree = work / str(i)
            export_tree(ROOT, tree, revision, ("src/openfreqbench",))
            dest = work / f"run{i}"
            dest.mkdir()
            env["PYTHONPATH"] = str(tree / "src")
            subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(Path(__file__).resolve()),
                    "--worker",
                    str(dest),
                    *(["--profile"] if i == 0 else []),
                ],
                cwd=work,
                env=env,
                check=True,
            )
            kernel = json.loads((dest / "kernel.json").read_text(encoding="utf8"))
            matrix = dest / "matrix"
            cmd = [
                sys.executable,
                "-B",
                "-m",
                "openfreqbench",
                "matrix",
                "run",
                "--method",
                "CKF",
                "--seed",
                "123",
                "--trials",
                "1",
                "--workers",
                "1",
                "-o",
                str(matrix),
            ]
            for scenario in SCENARIOS:
                cmd.extend(["--scenario", scenario])
            start = time.perf_counter()
            completed = subprocess.run(
                cmd,
                cwd=work,
                env=env,
                capture_output=True,
                text=True,
            )
            elapsed = time.perf_counter() - start
            if completed.returncode:
                raise RuntimeError(
                    f"Matrix failed at {revision}: {completed.stderr[-2000:]}",
                )
            report["revisions"].append(
                dict(revision=revision, kernel=kernel, matrix_seconds=elapsed),
            )
            if i == 0:
                report["baseline_profile"] = (dest / "profile.txt").read_text(
                    encoding="utf8",
                )
        before, after = (work / f"run{i}" for i in (0, 1))
        for scenario in SCENARIOS:
            with (
                np.load(before / (scenario + ".npz")) as a,
                np.load(after / (scenario + ".npz")) as b,
            ):
                report["parity"][scenario] = validate_parity(a, b)
        for a, b in zip(
            report["revisions"][0]["kernel"]["rows"],
            report["revisions"][1]["kernel"]["rows"],
            strict=True,
        ):
            if a["input_sha256"] != b["input_sha256"]:
                raise ValueError("Input identity changed")
    with output.open("x", encoding="utf8") as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--profile", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        worker(args.worker, args.profile)
    elif args.output:
        run(args.output)
    else:
        parser.error("--output is required")


if __name__ == "__main__":
    main()
