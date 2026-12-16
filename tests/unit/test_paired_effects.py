from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import typer
from typer.testing import CliRunner

from openfreqbench.application.paired import EventCase, PairedTrial, score_prediction
from openfreqbench.application.protocol import EvaluationProtocol
from openfreqbench.application.spec import ExperimentSpec, MethodSpec
from openfreqbench.cli.commands.compare import compare_cmd
from openfreqbench.io.trace_store import DirectoryTraceStore, file_hash
from openfreqbench.metrics.event_windows import Window
from openfreqbench.reports.paired_effects import paired_effects, paired_rows


def _study(root: Path) -> DirectoryTraceStore:
    time = np.arange(1000) / 1000
    protocol = EvaluationProtocol(
        "fixture-v1",
        1,
        (Window("early", 0.1, 0.4), Window("late", 0.4, 0.8)),
        mode="absolute",
    )
    methods = ("base", "candidate", "other")
    plan = ExperimentSpec(
        "effects-fixture",
        "synthetic",
        (("fs_hz", 1000.0), ("nominal_hz", 60.0), ("event_s", None)),
        tuple(MethodSpec(name, "default", ()) for name in methods),
        42,
        (1, 2, 3),
        protocol,
        "python",
        1,
    )
    trials = []
    for seed in plan.seeds:
        case = EventCase(
            "synthetic",
            seed,
            1000.0,
            60.0,
            None,
            time,
            np.sin(2 * np.pi * 60 * time),
            np.full(time.shape, 60.0),
        )
        predictions = []
        for index, name in enumerate(methods):
            mask = np.ones(time.shape, dtype=bool)
            if seed == 3 and name == "candidate":
                mask[450] = False
            predictions.append(
                score_prediction(
                    case,
                    name,
                    "fixture",
                    np.full(time.shape, 60 + seed * 0.01 + index * 0.02),
                    mask,
                    protocol.resolve(case),
                ),
            )
        trials.append(PairedTrial(case, case.signal_sha256(), tuple(predictions)))
    store = DirectoryTraceStore(root / "evidence")
    store.save(plan, trials, {"code_sha256": "fixture-code"})
    return store


def _row(seed: int, method: str, rmse: float | None, status: str = "ok") -> dict:
    return {
        "seed": seed,
        "key": "w",
        "method": method,
        "rmse_hz": rmse,
        "status": status,
        "scenario": "s",
        "signal_sha256": f"signal-{seed}",
    }


def test_analytic_effects_reordering_and_fixed_seed() -> None:
    rows = [
        _row(s, method, value)
        for s in (1, 2, 3)
        for method, value in (
            ("base", float(s)),
            ("same", float(s)),
            ("offset", s + 0.25),
            ("other", 0.1),
        )
    ]
    same = paired_rows(rows, [1, 2, 3], ["w"], "base", "same")
    assert same["windows"][0]["mean_hz"] == 0
    assert same["windows"][0]["low_hz"] == same["windows"][0]["high_hz"] == 0
    result = paired_rows(
        rows,
        [1, 2, 3],
        ["w"],
        "base",
        "offset",
        confidence=0.9,
        seed=7,
    )
    assert result == paired_rows(
        list(reversed(rows)),
        [1, 2, 3],
        ["w"],
        "base",
        "offset",
        confidence=0.9,
        seed=7,
    )
    assert result["windows"][0]["mean_hz"] == pytest.approx(0.25)
    assert result["other_methods"] == ["other", "same"]


def test_failed_missing_incompatible_and_duplicate_pairs() -> None:
    rows = [
        _row(1, "base", 1),
        _row(1, "candidate", None, "invalid"),
        _row(2, "base", 2),
    ]
    result = paired_rows(rows, [1, 2], ["w"], "base", "candidate")
    window = result["windows"][0]
    assert window["eligible"] == 0 and window["mean_hz"] is None
    assert window["low_hz"] is None
    assert window["excluded"] == {"missing_pair": 1, "status": 1}
    assert all(pair["difference_hz"] is None for pair in result["pairs"])
    incompatible = [
        _row(1, "base", 1),
        {**_row(1, "candidate", 2), "signal_sha256": "different"},
    ]
    with pytest.raises(ValueError, match="Incompatible"):
        paired_rows(incompatible, [1], ["w"], "base", "candidate")
    with pytest.raises(ValueError, match="Duplicate"):
        paired_rows([rows[0], rows[0]], [1], ["w"], "base", "candidate")


def test_single_pair_has_no_interval_and_nonfinite_is_not_zero() -> None:
    one = paired_rows(
        [_row(1, "base", 1), _row(1, "candidate", 2)],
        [1],
        ["w"],
        "base",
        "candidate",
    )
    assert one["windows"][0]["mean_hz"] == 1
    assert one["windows"][0]["low_hz"] is None
    bad = paired_rows(
        [_row(1, "base", 1), _row(1, "candidate", float("nan"))],
        [1],
        ["w"],
        "base",
        "candidate",
    )
    assert bad["windows"][0]["excluded"] == {"nonfinite_rmse": 1}
    assert bad["pairs"][0]["difference_hz"] is None
    json.dumps(bad, allow_nan=False)


def test_verified_study_cli_round_trip_and_corrupt_trace(tmp_path: Path) -> None:
    store = _study(tmp_path / "study")
    result = paired_effects(store, "base", "candidate", seed=8, resamples=100)
    assert result["other_methods"] == ["other"]
    assert result["windows"][0]["mean_hz"] == pytest.approx(0.02)
    assert result["windows"][1]["eligible"] == 2
    app = typer.Typer()
    app.command()(compare_cmd)
    output = tmp_path / "export"
    run = CliRunner().invoke(
        app,
        [
            str(tmp_path / "study"),
            "--baseline",
            "base",
            "--candidate",
            "candidate",
            "--output",
            str(output),
            "--resamples",
            "100",
        ],
    )
    assert run.exit_code == 0, run.output
    exported = json.loads((output / "effects.json").read_text(encoding="utf-8"))
    assert exported["windows"][0]["mean_hz"] == pytest.approx(0.02)
    assert (output / "pairs.csv").is_file() and (output / "windows.csv").is_file()
    trace = next((store.root / "traces").glob("*.npz"))
    trace.write_bytes(trace.read_bytes() + b"corrupt")
    rejected = CliRunner().invoke(
        app,
        [
            str(store.root),
            "--baseline",
            "base",
            "--candidate",
            "candidate",
            "--output",
            str(tmp_path / "rejected"),
        ],
    )
    assert rejected.exit_code != 0 and "checksum" in rejected.output.lower()
    assert not (tmp_path / "rejected").exists()


def test_recomputed_scores_reject_rehashed_manifest_tampering(tmp_path: Path) -> None:
    store = _study(tmp_path / "study")
    manifest = store.root / "manifest.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["cases"][0]["predictions"][0]["scores"][0]["rmse_hz"] += 1
    manifest.write_text(json.dumps(data), encoding="utf-8")
    (store.root / "manifest.sha256").write_text(file_hash(manifest), encoding="ascii")
    with pytest.raises(ValueError, match="differs from trace"):
        paired_effects(store, "base", "candidate")
