"""Deterministic checks for paired dual-clock overhead decisions."""

import pytest
from scripts import benchmark_compute_model as clock
from scripts.benchmark_compute_model import _median_interval, benchmark, classify


def test_equal_cost_is_pass() -> None:
    result = classify([0.0] * 30, 0.0)
    assert result["status"] == "pass"
    assert result["estimate_fraction"] == 0


def test_three_percent_is_pass() -> None:
    assert classify([0.03] * 30, 0.0)["status"] == "pass"


def test_sustained_ten_percent_is_fail() -> None:
    result = classify([0.10] * 30, 0.0)
    assert result["status"] == "fail"
    assert result["lower_95_fraction"] > 0.05


def test_exact_five_percent_boundary_is_pass() -> None:
    # Direct ratio arithmetic represents this exact boundary without sqrt drift.
    exact = (105 - 100) / 100
    assert exact == 0.05
    assert classify([exact] * 30, 0.0)["status"] == "pass"


def test_asymmetric_order_is_inconclusive() -> None:
    result = classify([0.02] * 30, 0.100001)
    assert result["status"] == "inconclusive"


def test_noisy_drift_crossing_threshold_is_inconclusive() -> None:
    values = [0.0] * 10 + [0.03] * 10 + [0.12] * 10
    assert classify(values, 0.01)["status"] == "inconclusive"


def test_small_samples_have_null_interval() -> None:
    assert _median_interval([0.02] * 3) == (None, None)
    assert classify([0.02] * 3, 0.0)["status"] == "inconclusive"


def test_thirty_block_exact_interval_positions() -> None:
    low, high = _median_interval(list(range(30)))
    assert (low, high) == (9, 20)  # 1-based order statistics 10 and 21


def test_small_real_instrumentation_smoke() -> None:
    report = benchmark(frames=2, repetitions=2, seed=812)
    assert len(report["pairs"]) == 2
    assert [pair["order"] for pair in report["pairs"]] == ["AB", "BA"]
    assert all(
        set(pair["baseline"]) == {"wall_ns", "cpu_ns"} for pair in report["pairs"]
    )
    assert report["clock_sources"]["cpu"] == "time.process_time_ns"
    assert report["seed"] == 812


@pytest.mark.parametrize(
    ("cost", "status"),
    [(100, "pass"), (103, "pass"), (105, "pass"), (110, "fail")],
)
def test_paired_decision_uses_raw_timings_and_retains_zero_cpu(
    monkeypatch,
    cost,
    status,
):
    warmup = []

    def run(samples, timestamps, enabled):
        warmup.append(enabled)
        return len(timestamps)

    def measure(samples, timestamps, enabled, frames):
        return {"cpu_ns": 0, "wall_ns": cost if enabled else 100}

    monkeypatch.setattr(clock, "_run", run)
    monkeypatch.setattr(clock, "_measure", measure)
    report = benchmark(frames=1, repetitions=60)
    assert warmup == [False, True, True, False]
    assert report["pairs"][0]["cpu_overhead_fraction"] is None
    assert report["decision"]["estimate_fraction"] == pytest.approx((cost - 100) / 100)
    assert report["decision"]["status"] == status


def test_persistent_regression_still_fails_despite_order_drift():
    assert classify([0.15] * 30, 0.22)["status"] == "fail"
