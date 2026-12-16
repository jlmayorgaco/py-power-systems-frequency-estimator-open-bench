"""Window and interpolation checks for IpDFT frame tracking."""

import numpy as np
import pytest

from openfreqbench.estimators.frame_tracking_ipdft import IpDftFrameEstimator


@pytest.mark.parametrize("window", ["hann", "rectangular"])
def test_window_corrected_interpolation_recovers_off_bin_tone(window: str) -> None:
    fs_hz = 10_000.0
    true_frequency_hz = 60.37
    count = 2_000
    times = np.arange(count, dtype=float) / fs_hz
    signal = np.sin(2.0 * np.pi * true_frequency_hz * times + 0.73)
    estimator = IpDftFrameEstimator(
        fs_hz=fs_hz,
        window_samples=count,
        window=window,
        min_freq_hz=55.0,
        max_freq_hz=65.0,
    )
    frame = None
    for value, timestamp in zip(signal, times, strict=True):
        result = estimator.update(float(value), float(timestamp))
        if result is not None:
            frame = result
    assert frame is not None and frame.valid
    assert frame.frequency_hz == pytest.approx(true_frequency_hz, abs=1e-3)


def test_interpolated_dft_improves_on_three_bin_fft_peak_baseline() -> None:
    fs_hz = 10_000.0
    count = 2_000
    true_frequency_hz = 60.37
    times = np.arange(count, dtype=float) / fs_hz
    signal = np.sin(2.0 * np.pi * true_frequency_hz * times + 0.41)
    window = np.hanning(count)
    spectrum = np.abs(np.fft.rfft(signal * window))
    peak = int(np.argmax(spectrum))
    left, center, right = spectrum[peak - 1 : peak + 2]
    offset = 0.5 * (left - right) / (left - 2.0 * center + right)
    baseline = (peak + offset) * fs_hz / count
    estimator = IpDftFrameEstimator(
        fs_hz=fs_hz,
        window_samples=count,
        window="hann",
        min_freq_hz=55.0,
        max_freq_hz=65.0,
    )
    frame = None
    for value, timestamp in zip(signal, times, strict=True):
        result = estimator.update(float(value), float(timestamp))
        if result is not None:
            frame = result
    assert frame is not None and frame.frequency_hz is not None
    assert abs(frame.frequency_hz - true_frequency_hz) < abs(
        baseline - true_frequency_hz,
    )


def test_frequency_limits_and_window_configuration_are_validated() -> None:
    with pytest.raises(ValueError, match="window"):
        IpDftFrameEstimator(fs_hz=10_000.0, window_samples=64, window="blackman")
    with pytest.raises(ValueError, match="below Nyquist"):
        IpDftFrameEstimator(
            fs_hz=100.0,
            window_samples=64,
            min_freq_hz=40.0,
            max_freq_hz=60.0,
        )
