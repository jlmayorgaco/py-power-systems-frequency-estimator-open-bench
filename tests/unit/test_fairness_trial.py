from __future__ import annotations

from copy import deepcopy

import numpy as np
import pytest
from scripts.fairness_trial import (
    FRAMES,
    SUITE,
    make_signal,
    method_names,
    process_acquired_pll_frame,
    signal_digest,
    summarize,
    timing_values,
    validate_suite,
)

from openfreqbench.estimators.common.types import EstimatorOutput
from openfreqbench.estimators.frame_tracking import PhaseFrameTracker
from openfreqbench.scenarios.suite import load_suite


def _result(name: str) -> dict:
    return {
        "estimator": name,
        "cold_start_ms": 10.0,
        "error": None,
        "rows": [
            {
                "estimator": name,
                "frame": index,
                "signal_sha256": "signal",
                "frame_sha256": f"frame-{index}",
                "valid": True,
                "frequency_hz": 60.0,
                "latency_ms": 101.0,
                "rss_peak_mb": 100.0,
            }
            for index in range(FRAMES)
        ],
    }


def test_registered_workload_is_paired_and_has_twelve_methods() -> None:
    fs, size, nominal, seed = validate_suite(load_suite(SUITE))
    signal = make_signal(fs, size, nominal, seed)
    assert signal.shape == (24, 2000)
    assert signal_digest(signal) == signal_digest(make_signal(fs, size, nominal, seed))
    assert np.isfinite(signal).all()
    assert len(set(method_names())) == 12


def test_latency_includes_backlog_and_validates_clock_order() -> None:
    values = timing_values(
        1_000_000_000,
        1_200_000_000,
        1_250_000_000,
        1_260_000_000,
        0.1,
        0.0,
        0.1999,
    )
    assert values["latency_ms"] == pytest.approx(160.0)
    assert values["release_jitter_ms"] == pytest.approx(50.0)
    assert values["processing_ms"] == pytest.approx(10.0)
    for args in (
        (10, 20, 19, 30, 0.1, 0.0, 0.2),
        (10, 20, 21, 20, 0.1, 0.0, 0.2),
        (10, 20, 21, 30, float("nan"), 0.0, 0.2),
        (10, 20, 21, 30, 0.3, 0.0, 0.2),
    ):
        with pytest.raises(ValueError, match="timing"):
            timing_values(*args)


def test_summary_fails_closed_on_missing_invalid_or_over_budget_rows() -> None:
    suite = load_suite(SUITE)
    result = _result("A")
    rows, passed = summarize(["A"], [result], suite)
    assert passed and rows[0]["fair_pass"]

    rows, passed = summarize(["A", "B"], [result], suite)
    assert not passed and rows[1]["error"]
    for field, value in (
        ("valid", False),
        ("frequency_hz", float("nan")),
        ("latency_ms", float("nan")),
        ("rss_peak_mb", float("nan")),
    ):
        bad = deepcopy(result)
        bad["rows"][0][field] = value
        _, passed = summarize(["A"], [bad], suite)
        assert not passed
    bad = deepcopy(result)
    bad["rows"].pop()
    assert not summarize(["A"], [bad], suite)[1]
    bad = deepcopy(result)
    bad["rows"][0]["valid"] = False
    rows, passed = summarize(["A"], [bad], suite)
    assert not passed and rows[0]["rss_peak_mb"] == 100.0
    bad = deepcopy(result)
    bad["rows"][0]["latency_ms"] = 301.0
    for reading in bad["rows"]:
        reading["latency_ms"] = 301.0
    rows, passed = summarize(["A"], [bad], suite)
    assert not passed and not rows[0]["fair_pass"]


def test_summary_rejects_unpaired_and_duplicate_methods() -> None:
    suite = load_suite(SUITE)
    first, second = _result("A"), _result("B")
    second["rows"][0]["frame_sha256"] = "different"
    rows, passed = summarize(["A", "B"], [first, second], suite)
    assert not passed and all(row["error"] == "Unpaired signals" for row in rows)
    with pytest.raises(ValueError, match="Duplicate"):
        summarize(["A"], [first, first], suite)


class _TestPLL:
    NAME = "test"

    def __init__(self, fail_at: int | None = None) -> None:
        self.fail_at = fail_at
        self.reset_count = 0
        self.seen: list[float] = []

    def structural_latency_samples(self) -> int:
        return 2

    def reset(self) -> None:
        self.reset_count += 1
        self.seen.clear()

    def update(self, voltage: float, timestamp: float) -> EstimatorOutput:
        index = len(self.seen)
        self.seen.append(timestamp)
        return EstimatorOutput(
            frequency_hz=60.0,
            valid=index >= 2 and index != self.fail_at,
            phase_rad=2 * np.pi * 60 * timestamp,
            amplitude_pu=1.0,
        )


@pytest.mark.parametrize("fail_at", [None, 4])
def test_pll_acquisition_uses_each_sample_once_without_resetting_acquired_state(
    fail_at,
):
    pll = _TestPLL(fail_at)
    tracker = PhaseFrameTracker(
        pll,
        fs_hz=1000,
        window_s=0.01,
        report_rate_hz=100,
        voltage_base_v_rms=1,
    )
    times = np.arange(10) / 1000
    frequency, represented, valid, details = process_acquired_pll_frame(
        tracker,
        np.ones(10),
        times,
        1000,
        10,
    )
    assert pll.reset_count == 1
    assert pll.seen == pytest.approx(times)
    assert details["acquisition_samples"] == 2
    assert details["acquisition_valid_samples"] == 0
    assert details["tracker_window_samples"] == 8
    assert represented == pytest.approx((times[2] + times[-1]) / 2)
    assert valid is (fail_at is None)
    if fail_at is None:
        assert frequency == pytest.approx(60)
        assert details["first_post_acquisition_invalid_sample"] is None
    else:
        assert frequency is None
        assert details["first_post_acquisition_invalid_sample"] == fail_at
