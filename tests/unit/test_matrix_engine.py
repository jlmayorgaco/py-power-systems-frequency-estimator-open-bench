"""Regression controls for registry execution and release-time numerical repairs."""

from pathlib import Path

import numpy as np
import pytest

from openfreqbench.application.matrix import (
    DEFAULT_WEIGHTS,
    _predict,
    evaluate_matrix,
    plan_matrix,
)
from openfreqbench.estimators.registry import EstimatorRegistry


@pytest.mark.parametrize(
    "name,tolerance",
    [("Koopman_RKDPMU", 0.001), ("ANF", 0.005), ("RDFT", 0.3), ("FFTPeak", 1.5)],
)
@pytest.mark.parametrize("frequency", [50.0, 55.0, 64.0])
def test_causal_tone_and_reset(name: str, tolerance: float, frequency: float) -> None:
    times = np.arange(10000) / 10000
    voltage = np.sin(2 * np.pi * frequency * times + 0.4)
    nominal = 50 if frequency == 50 else 60
    row, y = _predict(name, times, voltage, 10000.0, nominal, DEFAULT_WEIGHTS)
    assert row["valid"] > 8000
    assert np.mean(y[6000:]) == pytest.approx(frequency, abs=tolerance)
    assert row["first_valid_sample"] >= row["latency_samples"]
    # The matrix gives the nominal only to RDFT here. ANF reads the key since #340.
    config = {"nominal_hz": nominal} if name == "RDFT" else {}
    estimator = EstimatorRegistry.build(name, config=config)
    for _ in range(2):
        outputs = [
            estimator.update(float(v), float(t))
            for v, t in zip(voltage[:1100], times[:1100], strict=True)
        ]
        np.testing.assert_allclose(
            y[:1100],
            [o.frequency_hz if o.valid else np.nan for o in outputs],
            equal_nan=True,
        )
        estimator.reset()


def test_block_silence_and_configuration() -> None:
    for name in ("FFTPeak", "Koopman_RKDPMU"):
        estimator = EstimatorRegistry.build(name)
        assert not any(estimator.update(0).valid for _ in range(1024))
        with pytest.raises(ValueError):
            EstimatorRegistry.build(name, config={"window_size": 1})
    with pytest.raises(ValueError):
        EstimatorRegistry.build("Koopman_RKDPMU", config={"kernel": "other"})


def test_all_estimators_share_voltage_and_timing_without_stub_scores(
    tmp_path: Path,
) -> None:
    # Exercise all registrations without making the optional Torch runtime a dependency.
    scenario = "G1_E1_1_Pure_60Hz"
    plan = plan_matrix([], [scenario], 40124, 1)
    rows = evaluate_matrix(plan, weights=tmp_path / "absent.pt")
    assert {r["method"] for r in rows} == set(EstimatorRegistry.list_names())
    assert len({r["input_sha256"] for r in rows}) == 1
    unavailable = [r for r in rows if r["status"] == "unavailable"]
    assert [(r["method"], r["rmse_hz"]) for r in unavailable] == [("PI_GRU", None)]
    scored = [r for r in rows if r["status"] == "scored"]
    assert len(scored) == len(rows) - 1
    assert len({r["common_mask_sha256"] for r in scored}) == 1
    assert all(0 < r["common_samples"] <= r["valid"] <= r["samples"] for r in scored)
    assert all(np.isfinite(r["common_rmse_hz"]) for r in scored)


def test_repeatable_subset_changes_support_but_preserves_predictions() -> None:
    cases = ["G1_E2_Gaussian_Noise"]
    rows = evaluate_matrix(plan_matrix(["ZeroCrossing", "Goertzel"], cases, 817, 2))
    alone = evaluate_matrix(plan_matrix(["ZeroCrossing"], cases, 817, 1))[0]
    assert rows[0]["input_sha256"] != rows[-1]["input_sha256"]
    assert rows[1]["prediction_sha256"] == alone["prediction_sha256"]
    assert rows[1]["common_samples"] < alone["common_samples"]
    assert rows[1]["common_mask_sha256"] == rows[0]["common_mask_sha256"]


def test_invalid_output_is_retained(monkeypatch: pytest.MonkeyPatch) -> None:
    def bad(self: object, voltage: float, timestamp: float) -> None:
        raise ArithmeticError("private context")

    monkeypatch.setattr(EstimatorRegistry.get("ZeroCrossing"), "update", bad)
    plan = plan_matrix(
        ["ZeroCrossing", "Baseline_Passthrough"],
        ["G1_E1_Pure_50Hz"],
        7,
        1,
    )
    baseline, failure = evaluate_matrix(plan)
    assert failure["reason"] == "ArithmeticError" and failure["rmse_hz"] is None
    assert baseline["rmse_hz"] == pytest.approx(0)
