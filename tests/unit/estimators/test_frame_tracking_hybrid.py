"""Reliability weighting and rejection checks for frame-frequency fusion."""

import pytest

from openfreqbench.estimators.frame_tracking_hybrid import (
    CalibratedFrequencyCandidate,
    blend_calibrated_frequencies,
)


def test_inverse_variance_blend_reports_weights_and_nominal_uncertainty() -> None:
    result = blend_calibrated_frequencies(
        (
            CalibratedFrequencyCandidate("FFT", 60.1, 0.04, 20.0, 1.0),
            CalibratedFrequencyCandidate("PLL", 59.9, 0.04, 20.0, 1.0),
        ),
    )
    assert result.valid
    assert result.frequency_hz == pytest.approx(60.0)
    assert result.method_weights == {"FFT": 0.5, "PLL": 0.5}
    assert result.nominal_independent_uncertainty_hz == pytest.approx((0.02) ** 0.5)
    assert result.uncertainty_assumes_independent_errors


def test_snr_adjustment_and_invalid_candidates_are_explicit() -> None:
    result = blend_calibrated_frequencies(
        (
            CalibratedFrequencyCandidate("FFT", 60.2, 0.01, 30.0, 2.0),
            CalibratedFrequencyCandidate("EKF", 59.8, 0.01, 20.0, 2.0),
            CalibratedFrequencyCandidate(
                "failed",
                50.0,
                0.0001,
                60.0,
                2.0,
                valid=False,
            ),
        ),
    )
    assert result.valid_methods == ("FFT", "EKF")
    assert result.method_weights["FFT"] > 0.9
    assert result.frequency_hz is not None and result.frequency_hz > 60.0


def test_all_invalid_candidates_return_invalid_without_fabricated_value() -> None:
    result = blend_calibrated_frequencies(
        (CalibratedFrequencyCandidate("EKF", 60.0, 0.01, 20.0, 1.0, valid=False),),
    )
    assert not result.valid
    assert result.frequency_hz is None
    assert result.method_weights == {}


def test_unaligned_or_unqualified_calibration_is_rejected() -> None:
    with pytest.raises(ValueError, match="same finite represented time"):
        blend_calibrated_frequencies(
            (
                CalibratedFrequencyCandidate("FFT", 60.0, 0.01, 20.0, 1.0),
                CalibratedFrequencyCandidate("EKF", 60.1, 0.01, 20.0, 1.1),
            ),
        )
    with pytest.raises(ValueError, match="positive and finite"):
        blend_calibrated_frequencies(
            (CalibratedFrequencyCandidate("FFT", 60.0, 0.0, 20.0, 1.0),),
        )
