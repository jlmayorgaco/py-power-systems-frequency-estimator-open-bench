"""Finite-difference truth validator checks for synthetic generator families."""

import pytest

from openfreqbench.scenarios.generators import (
    generate_frequency_ramp,
    generate_frequency_step,
    generate_linear_chirp,
)
from openfreqbench.scenarios.validation import validate_truth


@pytest.mark.parametrize(
    ("signal", "truth"),
    [
        generate_frequency_step(
            f0_hz=60.0,
            steps=[(0.5, 1.0), (1.0, -2.0)],
            fs_hz=1000.0,
            duration_s=1.5,
        ),
        generate_frequency_ramp(
            f0_hz=60.0,
            rocof_hz_s=2.0,
            fs_hz=1000.0,
            duration_s=1.0,
        ),
        generate_linear_chirp(
            f_start_hz=50.0,
            f_end_hz=60.0,
            fs_hz=1000.0,
            duration_s=1.0,
        ),
    ],
)
def test_step_ramp_and_chirp_truth_pass_with_event_and_edge_exclusions(signal, truth):
    report = validate_truth(signal, truth, fs_hz=1000.0, tol=1e-6)
    assert report.passed, report.messages
    assert report.metrics["phase_frequency_hz"].n_checked > 0
    assert report.metrics["rocof_hz_s"].n_checked > 0
    assert "edge intervals" in report.windowing


def test_mutated_frequency_truth_fails_with_metric_delta_and_message():
    signal, truth = generate_frequency_ramp(
        f0_hz=60.0,
        rocof_hz_s=1.0,
        fs_hz=1000.0,
        duration_s=1.0,
    )
    corrupted = truth.copy(deep=True)
    corrupted.loc[200:, "f_true_hz"] += 0.1
    report = validate_truth(signal, corrupted, fs_hz=1000.0, tol=1e-6)
    assert not report.passed
    assert not report.metrics["phase_frequency_hz"].passed
    assert any("phase_frequency_hz" in message for message in report.messages)
    assert report.metrics["phase_frequency_hz"].max_abs_delta == pytest.approx(0.1)


def test_rocof_discontinuity_intervals_are_excluded_and_edges_are_counted():
    signal, truth = generate_frequency_ramp(
        f0_hz=60.0,
        rocof_hz_s=10.0,
        fs_hz=1000.0,
        duration_s=1.0,
        clip_hz=(45.0, 65.0),
    )
    report = validate_truth(signal, truth, fs_hz=1000.0, tol=1e-6, edge_samples=2)
    assert report.passed, report.messages
    assert report.metrics["rocof_hz_s"].n_excluded >= 5


def test_bad_sampling_rate_and_signal_shape_fail_clearly():
    signal, truth = generate_frequency_ramp(
        f0_hz=60.0,
        rocof_hz_s=0.0,
        fs_hz=1000.0,
        duration_s=0.5,
    )
    report = validate_truth(signal, truth, fs_hz=900.0, tol=1e-6)
    assert not report.metrics["sampling_period_s"].passed
    with pytest.raises(ValueError, match="same length"):
        validate_truth(signal[:-1], truth, fs_hz=1000.0, tol=1e-6)
