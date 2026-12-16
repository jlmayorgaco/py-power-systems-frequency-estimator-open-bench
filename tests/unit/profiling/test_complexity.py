"""Complexity calibration recovers fits without hiding provenance."""

import json

import pytest

from openfreqbench.profiling.complexity import fit_complexity, fit_complexity_groups


def test_linear_fit_exports_recoverable_measured_coefficients() -> None:
    fit = fit_complexity(
        [100, 200, 400, 800],
        [1_250, 2_250, 4_250, 8_250],
        estimator="sample-estimator",
        source="measured",
    )
    assert fit.slope_ns_per_sample == pytest.approx(10, rel=0.05)
    assert fit.intercept_ns == pytest.approx(250, rel=0.05)
    assert fit.r_squared == pytest.approx(1)
    payload = json.loads(json.dumps(fit.as_dict()))
    assert payload["source"] == "measured"
    assert payload["tte_unit"] == "ns"


def test_multiple_estimators_are_aggregated_separately() -> None:
    results = fit_complexity_groups(
        {
            "linear": ([10, 20, 30], [20, 40, 60]),
            "constant": ([10, 20, 30], [50, 50, 50]),
        },
        source="synthetic",
    )
    assert results["linear"]["slope_ns_per_sample"] == pytest.approx(2)
    assert results["constant"]["slope_ns_per_sample"] == pytest.approx(0)
    assert {value["source"] for value in results.values()} == {"synthetic"}


def test_identical_fit_reproduces_coefficients_without_rng() -> None:
    sizes = [2, 7, 19, 45, 101]
    tte = [31, 80, 199, 459, 1023]
    first = fit_complexity(sizes, tte, estimator="deterministic", source="measured")
    second = fit_complexity(sizes, tte, estimator="deterministic", source="measured")
    assert abs(first.slope_ns_per_sample - second.slope_ns_per_sample) <= 1e-8
    assert abs(first.intercept_ns - second.intercept_ns) <= 1e-8


@pytest.mark.parametrize(
    ("sizes", "tte", "source"),
    [
        ([1, 1], [1, 2], "measured"),
        ([1, 2], [-1, 3], "measured"),
        ([1, float("nan")], [1, 2], "measured"),
        ([0, 2], [1, 2], "measured"),
        ([1, 2], [1, 2], "unknown"),
    ],
)
def test_invalid_calibration_inputs_are_rejected(sizes, tte, source) -> None:
    with pytest.raises(ValueError):
        fit_complexity(sizes, tte, estimator="method", source=source)
