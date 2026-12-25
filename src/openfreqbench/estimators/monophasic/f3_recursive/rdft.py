"""
estimators/monophasic/f3_recursive/rdft.py  [CANONICAL]

RDFTEstimator — Recursive (Sliding-Window) DFT frequency estimator.

Algorithm
─────────
  1. Maintain a complex phasor at the nominal frequency bin using the
     sliding-DFT identity (O(1) per sample):
       X[n] = (X[n-1] + v[n] - v[n-N]) · e^(j·2π·k₀/N)
     where k₀ = round(f_nom · N / fs).

  2. Extract frequency from the inter-sample phase difference:
       phase_diff[n] = arg(X[n] · conj(X[n-1]))
       f̂[n] = mean(phase_diff, window=N_avg) · fs / (2π)

  3. Output is held at the nominal frequency until the sliding buffer is full.

Complexity:  O(1) per sample (O(N) amortised across the buffer lifetime).
Latency:     one full buffer fill. That is window_size samples by default and
             nominal_cycles · fs / nominal_hz under "nominal-cycles-v1".

References
──────────
  Jacobsen, E. & Lyons, R. (2003). "The sliding DFT." IEEE Signal Process.
  Mag., 20(2), 74-80.
"""

from __future__ import annotations

from collections import deque
import math
import operator
from typing import Any, SupportsIndex

from openfreqbench.estimators.common.base import BaseEstimator
from openfreqbench.estimators.common.types import (
    EstimatorOutput,
    EstimatorSpec,
    TuningParam,
    TuningSpec,
)
from openfreqbench.estimators.common.validity import frame_support, requires_in_band


def integer_cycle_window(fs: float, nominal_hz: float, cycles: SupportsIndex) -> int:
    """Return the window length holding exactly ``cycles`` nominal cycles.

    Parameters
    ----------
    fs, nominal_hz : float
        Sampling rate and nominal frequency in hertz.
    cycles : int or NumPy integer
        Positive number of nominal cycles.

    Returns
    -------
    int
        Window length in samples.

    Raises
    ------
    TypeError
        If ``cycles`` is a boolean or not an integer.
    ValueError
        If an argument is out of range or the span is not a whole number of
        samples. Rounding would leave a residual image, so it is not applied.
    """
    if not (math.isfinite(fs) and math.isfinite(nominal_hz)):
        raise ValueError("Expected finite frequencies")
    if not 0 < nominal_hz < fs / 2:
        raise ValueError("Nominal frequency must be inside the Nyquist interval")
    if isinstance(cycles, bool):
        raise TypeError("Expected an integer number of nominal cycles")
    count = operator.index(cycles)
    if count < 1:
        raise ValueError("Expected a positive number of nominal cycles")
    span = count * fs / nominal_hz
    window = round(span)
    if not math.isclose(span, window, rel_tol=1e-12):
        raise ValueError(
            f"{count} cycles of {nominal_hz} Hz span {span:.6g} samples at {fs} Hz, "
            "not a whole number",
        )
    return window


class RDFTEstimator(BaseEstimator):
    """
    Recursive (Sliding) DFT frequency estimator.

    Tracks the fundamental phasor without a full FFT on every sample.
    Well-suited for near-nominal frequency tracking in real-time applications.

    The optional ``window_policy`` selects the window length. "legacy-v1"
    (default) uses ``window_size``. "nominal-cycles-v1" ignores ``window_size``
    and spans ``nominal_cycles`` (default 3) cycles of ``nominal_hz``, which
    must be a whole number of samples. This cancels the negative-frequency
    image at the nominal frequency only.

    The optional ``validity_policy`` selects the mask only, never the frequency.
    "legacy-v1" (default) keeps ``valid`` while the previous output is held
    because the raw estimate left the band. "in-band-v1" withdraws validity on
    those samples and while the whole window is constant. "explained-refill-v1"
    also requires that one tone explains enough of the window, evaluated on each
    sample at O(N) cost, and a refilled support after a dropout (#312).
    """

    SPEC = EstimatorSpec(
        name="RDFT",
        family="Recursive",
        family_path="monophasic/f3_recursive",
        complexity="O(1)",
        latency_type="causal",
        nominal_freq_hz=60.0,
        min_valid_freq_hz=40.0,
        max_valid_freq_hz=80.0,
    )

    @classmethod
    def default_config(cls) -> dict[str, Any]:
        return {"fs": 10_000.0, "window_size": 256, "phase_avg": 8}

    @classmethod
    def tuning_spec(cls) -> TuningSpec:
        return TuningSpec(
            params=[
                TuningParam(
                    name="window_size",
                    default=256,
                    type="int",
                    values=[64, 128, 256, 512, 1024],
                    description=(
                        "Sliding DFT window length N (samples). "
                        "Larger → finer frequency resolution, higher latency."
                    ),
                ),
                TuningParam(
                    name="phase_avg",
                    default=8,
                    type="int",
                    values=[1, 2, 4, 8, 16, 32],
                    description=(
                        "Number of phase-difference samples to average for "
                        "the frequency estimate.  Larger → smoother, slower."
                    ),
                ),
            ],
            objective="RMSE_HZ",
        )

    def _window_length(self) -> int:
        policy = self._config.get("window_policy", "legacy-v1")
        if policy == "legacy-v1":
            return int(self._config.get("window_size", 256))
        if policy != "nominal-cycles-v1":
            raise ValueError(f"Unknown RDFT window_policy: {policy!r}")
        return integer_cycle_window(
            float(self._config.get("fs", 10_000.0)),
            float(self._config.get("nominal_hz", self.NOMINAL_FREQ_HZ)),
            self._config.get("nominal_cycles", 3),
        )

    def reset(self) -> None:
        fs = float(self._config.get("fs", 10_000.0))
        N = self._window_length()
        avg = int(self._config.get("phase_avg", 8))

        self._fs = fs
        self._N = N
        self._avg = avg

        # Nominal DFT bin and rotation factor
        k0 = max(
            1,
            round(float(self._config.get("nominal_hz", self.NOMINAL_FREQ_HZ)) * N / fs),
        )
        self._k0 = k0
        angle = 2.0 * math.pi * k0 / N
        self._W = complex(math.cos(angle), math.sin(angle))

        # State
        self._buf: deque[float] = deque([0.0] * N, maxlen=N)
        self._X: complex = 0j
        self._tracking = False
        self._requires_in_band = requires_in_band(self._config, "RDFT")
        # The average also covers the phase differences of the last samples.
        self._refill = frame_support(self._config, N, N + avg)
        self._raw_in_band = False
        self._last_v: float = math.nan
        self._equal_samples: int = 0
        self._n: int = 0
        self._f_est: float = self.NOMINAL_FREQ_HZ
        self._phase_diffs: deque[float] = deque(maxlen=avg)

    def structural_latency_samples(self) -> int:
        return self._window_length()

    def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput:
        f = self._step(float(voltage))
        valid = (
            self._tracking
            and self._n > self.structural_latency_samples()
            and self.MIN_VALID_FREQ_HZ <= f <= self.MAX_VALID_FREQ_HZ
        )
        if self._requires_in_band:
            # A constant window has no tone. Its phasor is rounding residue that
            # rotates at the bin frequency, which lies in the band.
            same = voltage == self._last_v
            self._equal_samples = self._equal_samples + 1 if same else 1
            self._last_v = float(voltage)
            valid = valid and self._raw_in_band and self._equal_samples < self._N
        if self._refill is not None:
            refilled = self._refill.push(float(voltage))
            valid = valid and refilled and self._refill.explains(self._buf, f, self._fs)
        return EstimatorOutput(frequency_hz=f, valid=valid)

    # ── Internal algorithm ────────────────────────────────────────────────────

    def _step(self, v_sample: float) -> float:
        v = float(v_sample)
        oldest = self._buf[0]
        self._buf.append(v)
        self._n += 1

        X_new = (self._X + v - oldest) * self._W
        self._raw_in_band = False

        if self._n > self._N:
            if abs(self._X) > 1e-10 and abs(X_new) > 1e-10:
                pd = X_new * self._X.conjugate()
                phase_diff = math.atan2(pd.imag, pd.real)
                self._phase_diffs.append(phase_diff)

            else:
                self._phase_diffs.clear()
                self._tracking = False

            if self._phase_diffs:
                avg_pd = sum(self._phase_diffs) / len(self._phase_diffs)
                f_raw = avg_pd * self._fs / (2.0 * math.pi)
                if self.MIN_VALID_FREQ_HZ < f_raw < self.MAX_VALID_FREQ_HZ:
                    self._f_est = f_raw
                    self._tracking = True
                    self._raw_in_band = True

        self._X = X_new
        return self._f_est
