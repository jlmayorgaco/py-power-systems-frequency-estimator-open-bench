"""Regression evidence for frame baselines and deterministic six-method pilot outputs."""

from copy import deepcopy
from pathlib import Path

import numpy as np
from scripts.profile_estimators import SUITE, run as run_frame_profile
from scripts.profile_pilot import _frame_baseline_rows, _pilot_method_evidence

from openfreqbench.cli.commands.pilot import _execute, load_pilot

PILOT = Path(__file__).parents[3] / "examples" / "pilot_6x8.yaml"


def test_fft_and_goertzel_baseline_metrics_are_finite_at_low_snr(
    tmp_path: Path,
) -> None:
    output = tmp_path / "frame-profile"
    run_frame_profile(output, SUITE)
    rows = []
    import csv

    with (output / "profile.csv").open(encoding="utf8", newline="") as stream:
        rows.extend(csv.DictReader(stream))
    assert {row["method"] for row in rows} == {"FFTPeakEstimator", "GoertzelEstimator"}
    assert {float(row["snr_db"]) for row in rows} == {10.0, 20.0, 30.0}
    assert all(np.isfinite(float(row["fe_abs_p95_hz"])) for row in rows)
    assert all(np.isfinite(float(row["interval_rfe_abs_p95_hz_s"])) for row in rows)
    assert all(row["prediction_sha256"] for row in rows)
    evidence_rows = _frame_baseline_rows(output / "profile.csv")
    assert len(evidence_rows) == len(rows)
    assert all(
        row["direct_rocof_status"].startswith("unevaluable") for row in evidence_rows
    )
    assert all(
        row["delivery_latency_status"].startswith("unevaluable")
        for row in evidence_rows
    )


def test_six_method_pilot_outputs_repeat_for_the_same_seed() -> None:
    recipe = deepcopy(load_pilot(PILOT))
    recipe["protocol"]["seeds"] = [42]
    first = _execute(recipe)
    second = _execute(recipe)

    def stable_rows(result):
        return sorted(
            (
                row["case"]["method"],
                row["case"]["family"],
                row["seed"],
                row.get("signal_sha256"),
                row.get("rmse_hz"),
                row.get("bias_hz"),
                row.get("coverage"),
            )
            for row in result["results"]
        )

    assert stable_rows(first) == stable_rows(second)
    assert {row[0] for row in stable_rows(first)} == set(recipe["methods"])


def test_missing_rocof_delivery_and_per_method_rss_stay_unevaluable() -> None:
    data = {"protocol": {}, "results": []}
    evidence = _pilot_method_evidence(data, {}, {})
    assert len(evidence) == 6
    assert all(row["rocof_rmse_hz_s"] is None for row in evidence.values())
    assert all(row["latency_ms_p95"] is None for row in evidence.values())
    assert all(row["rss_peak_mb"] is None for row in evidence.values())
    assert all(
        row["latency_status"].startswith("unevaluable") for row in evidence.values()
    )
