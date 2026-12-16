"""Enforce the documented compute-model overhead budget on a real workload."""

from scripts.benchmark_compute_model import benchmark


def test_compute_model_overhead_stays_within_documented_budget() -> None:
    report = benchmark(frames=320, repetitions=8)
    assert report["alternating_repetitions_per_mode"] >= 6
    assert report["overhead_fraction"] <= report["threshold_fraction"]
