"""Controls for the phase-history comparison and its locked schedule."""

from dataclasses import replace

import numpy as np
import pytest
from scripts import study_hybrid_phase as study
from scripts.study_hybrid_ramp import measure_record

from openfreqbench.estimators.hybrid_phase import (
    BLOCK_TIMES_S,
    CENTER_S,
    PhaseBand,
    PhaseFusionEstimator,
    PhaseHistory,
    observe,
)


def _history(snr: int) -> PhaseHistory:
    t = BLOCK_TIMES_S - CENTER_S
    phase = 0.15 + 0.43 * t - 0.91 * t**2
    return PhaseHistory(snr, (phase, phase[2:], phase[2:]), (61.0, 59.0))


def _model() -> PhaseFusionEstimator:
    return PhaseFusionEstimator(
        {
            band: PhaseBand(np.zeros((3, 3)), np.diag(np.roll([1.0, 2.0, 4.0], i)))
            for i, band in enumerate(study.BANDS)
        },
    )


def test_phase_derivative_at_represented_instant_and_observed_weights():
    model = _model()
    for i, band in enumerate(study.BANDS):
        result = model.fuse(_history(band))
        assert result.frequency_hz == pytest.approx(60.43, abs=1e-12)
        assert result.individual_hz == pytest.approx((60.43,) * 3, abs=1e-12)
        assert result.uniform_hz == pytest.approx(60.43, abs=1e-12)
        assert result.weights == pytest.approx(np.roll([4.0, 2.0, 1.0], i) / 7)
        assert result.represented_time_s == pytest.approx(0.74995)
        assert result.available_time_s == pytest.approx(0.9999)


def test_real_trackers_agree_with_prior_final_frame_controls():
    case = (9011001, 10, -0.8, -2.0)
    row, _, _ = measure_record(*case)
    history, fft, failure = study._measure(case)
    assert history is not None and not failure
    for name, hz in zip(study.METHODS, (fft, *history.final_tracker_hz), strict=True):
        assert hz == pytest.approx(row["methods"][name]["frequency_hz"], abs=1e-10)
    assert history.snr_db == pytest.approx(10.0, abs=1.0)
    assert abs(_model().fuse(history).frequency_hz - 59.2) < 0.05


def test_calibration_rejects_small_or_mixed_bands():
    pair = (_history(10), np.zeros(10))
    with pytest.raises(ValueError, match="48 records"):
        PhaseBand.fit([pair] * 47)
    with pytest.raises(ValueError, match="one observed"):
        PhaseBand.fit([pair] * 47 + [(_history(20), np.zeros(10))])
    with pytest.raises(ValueError, match="reference"):
        PhaseBand.fit([(pair[0], np.zeros(9))] * 48)


def test_bad_waveform_or_band_is_not_imputed():
    for y, rate in [
        (np.zeros(10000), 10000),
        (np.ones(9999), 10000),
        (np.full(10000, np.nan), 10000),
        (np.ones(10000), 20000),
    ]:
        with pytest.raises(ValueError):
            observe(y, fs_hz=rate)
    with pytest.raises(ValueError, match="calibrated"):
        _model().fuse(_history(36))
    with pytest.raises(ValueError, match="invalid block"):
        _model().fuse(replace(_history(10), phases=(np.ones(9), np.ones(8), np.ones(8))))


def test_independent_balanced_schedule_and_gain():
    fit = study.schedule(True)
    test = study.schedule(False)
    assert len({c[0] for c in fit + test}) == 2160
    assert len(fit) == 432 and len(test) == 1728
    for snr in study.BANDS:
        for offset in study.OFFSETS:
            for slope in study.SLOPES:
                assert sum(c[1:] == (snr, offset, slope) for c in test) == 48
    result = study.summarize(np.array([[3.0, 2.0, 1.0, 0.9, 1.0, 1.0, 1.0, 0.94]]))
    assert result["gain_raw"] == pytest.approx(0.06)
    assert result["gain_history"] < 0
