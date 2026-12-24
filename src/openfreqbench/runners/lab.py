"""Run or independently reproduce an explicitly trusted local estimator."""

from __future__ import annotations

from contextlib import redirect_stdout
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np

from openfreqbench.application.lab_environment import version_lock
from openfreqbench.application.research import Row
from openfreqbench.io.lab import assets, read_lab, seal_lab
from openfreqbench.io.research import _json, read_trials
from openfreqbench.io.trace_store import file_hash, new_directory
from openfreqbench.runners.research import benchmark


def _snapshot(folder: Path, method: Path, expected: str) -> Path:
    if method.suffix.lower() != ".py" or method.is_symlink() or not method.is_file():
        raise ValueError("Supply a trusted Python file")
    saved = folder / "candidate.py"
    saved.write_bytes(method.read_bytes())
    if file_hash(saved) != expected:
        raise ValueError("Candidate source differs from the recorded method")
    return saved


def run_lab(
    method: Path,
    output: Path,
    *,
    modules: list[Path],
    weights: list[Path],
    license_id: str,
    dependencies: list[str],
    seed: int,
    trials: int,
) -> Row:
    lock = version_lock(tuple(dependencies))
    m, w = assets(modules), assets(weights)
    with new_directory(output) as stage, TemporaryDirectory() as tmp:
        saved = _snapshot(Path(tmp), method, assets([method])[0])
        with redirect_stdout(sys.stderr):
            benchmark(saved, stage / "evidence", seed=seed, trials=trials)
        if (m, w) != (assets(modules), assets(weights)):
            raise ValueError("Declared files changed while the method ran")
        seal_lab(stage, lock, m, w, license_id)
        _, result = read_lab(stage)
    return result


def reproduce_lab(
    folder: Path,
    method: Path,
    expected: str,
    *,
    modules: list[Path],
    weights: list[Path],
) -> Row:
    data, report = read_lab(folder, expected)
    if not report["engine_matches"] or report["environment_differences"]:
        raise ValueError("Environment differs from the version or engine lock")
    if (
        assets(modules) != data["module_sha256"]
        or assets(weights) != data["weight_sha256"]
    ):
        raise ValueError("Declared module or weight differs from its recorded digest")
    plan = data["protocol"]
    with TemporaryDirectory() as tmp:
        saved = _snapshot(Path(tmp), method, plan["method_sha256"])
        output = Path(tmp) / "new"
        with redirect_stdout(sys.stderr):
            benchmark(saved, output, trials=plan["trials"], seed=plan["seed"])
        if _json(output / "plan.json") != plan:
            raise ValueError("Replay protocol changed")
        original = read_trials(folder / "evidence", plan)
        replay = read_trials(output, plan)
        for a, b in zip(original, replay, strict=True):
            if (
                a.signal_sha256 != b.signal_sha256
                or a.reasons != b.reasons
                or not np.array_equal(
                    a.predictions,
                    b.predictions,
                    equal_nan=True,
                )
            ):
                raise ValueError(f"Prediction mismatch on {a.scenario}, seed {a.seed}")
        if (
            assets(modules) != data["module_sha256"]
            or assets(weights) != data["weight_sha256"]
        ):
            raise ValueError("Declared inputs changed during replay")
    report["predictions_reproduced"] = not report["failed_trials"]
    report["replay_matches_saved_arrays"] = True
    return report
