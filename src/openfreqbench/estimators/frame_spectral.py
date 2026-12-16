"""Two frame controls for narrowband sinusoidal signals."""

from __future__ import annotations

import math

import numpy as np
from scipy.signal import lfilter
from scipy.signal.windows import blackmanharris

from openfreqbench.core.errors import EstimationError
from openfreqbench.core.pmu_frames import PMU_Input, PMU_Output
from openfreqbench.estimators.base import EstimatorBase


class FFTPeakEstimator(EstimatorBase):
    """Blackman-Harris peak with parabolic log-magnitude interpolation."""

    expected_complexity = "O(N log N)"

    def estimate(self, frame: PMU_Input) -> PMU_Output:
        self.validate_frame(frame)
        nfft = 32 * self.window_size
        signal = np.asarray(frame.samples, dtype=float)
        spectrum = np.abs(np.fft.rfft(signal * blackmanharris(self.window_size), nfft))
        k = int(np.argmax(spectrum))
        if k == 0 or k == len(spectrum) - 1 or min(spectrum[k - 1 : k + 2]) <= 0:
            raise EstimationError(
                "No resolved interior spectral peak",
                estimator="FFT peak",
            )
        left, peak, right = np.log(spectrum[k - 1 : k + 2])
        curvature = left - 2 * peak + right
        if not curvature < 0:
            raise EstimationError("Unresolved peak curvature", estimator="FFT peak")
        offset = 0.5 * (left - right) / curvature
        return PMU_Output(frame.timestamp, (float((k + offset) * self.fs_hz / nfft),))


class GoertzelEstimator(EstimatorBase):
    """Project a sinusoidal recurrence onto the nominal tone with a Goertzel filter.

    For an isolated tone the sum of the two neighbors is 2 cos(omega)
    times the sample. Project both sides with the same taper and recurrence.
    The ratio estimates the tone frequency even when it is off the nominal bin.
    """

    expected_complexity = "O(N)"

    def estimate(self, frame: PMU_Input) -> PMU_Output:
        self.validate_frame(frame)
        x = np.asarray(frame.samples, dtype=float)
        w = 2 * math.pi * self.nominal_hz / self.fs_hz
        data = np.stack((x[1:-1], (x[:-2] + x[2:]) * 0.5)) * np.hanning(x.size - 2)
        states = lfilter([1.0], [1.0, -2 * math.cos(w), 1.0], data, axis=-1)
        projected = states[:, -1] - np.exp(-1j * w) * states[:, -2]
        if abs(projected[0]) <= max(1e-14, 1e-8 * float(np.sum(np.abs(data[0])))):
            raise EstimationError("No resolved nominal tone", estimator="Goertzel")
        cosine = float((projected[1] / projected[0]).real)
        if not -1 < cosine < 1:
            raise EstimationError("Invalid sinusoid recurrence", estimator="Goertzel")
        hz = math.acos(cosine) * self.fs_hz / (2 * math.pi)
        return PMU_Output(frame.timestamp, (hz,))
