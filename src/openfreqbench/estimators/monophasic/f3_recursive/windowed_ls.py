"""
estimators/monophasic/f3_recursive/windowed_ls.py

Windowed periodogram-peak frequency estimator (registry ID ``WLS``)
===================================================================

Algorithm
---------
Every ``hop_size`` samples, estimates the frequency by maximising the squared
projection of the current window onto a complex sinusoid.  The window is
rectangular: there are no weights.

    S(ω) = |Σ_{n=0}^{N-1} y[n] · exp(-j ω n / fs)|² / N

This is the Schuster periodogram.  Its peak is the maximum-likelihood estimate
for a single complex exponential in white Gaussian noise.  For a real sinusoid
it only approximates the least-squares fit of
``A cos(ω t) + B sin(ω t)``, which this code does not solve: the negative
frequency image biases the peak, depending on the phase, when the window holds
few cycles (512 samples at 10 kHz hold about three at 60 Hz).

Search strategy
~~~~~~~~~~~~~~~
1. **Coarse search** (N_coarse = 64 points): evaluate S(ω) on a uniform
   frequency grid over [f_min, f_max].  Identify best bin f_coarse.

2. **Golden-section fine search**: 1-D minimisation of -S(ω) over the
   interval [f_coarse - Δ, f_coarse + Δ] where Δ is the coarse grid step
   (about 0.63 Hz for 40-80 Hz).  Stops at an interval below 1e-4 Hz.

Computational cost
~~~~~~~~~~~~~~~~~~
One search evaluates the criterion 64 times on the grid, 2 times to open the
golden section and once per golden-section iteration, at most 86 times in all
with the default band and tolerance.  That number does not depend on the window
length N.  Each evaluation computes N phases, N cosines, N sines and two dot
products of length N (five with ``real-ls-v1``), so a search is O(N).

``update()`` searches once every ``hop_size`` samples (H) and otherwise only
appends to the buffer, which is O(N / H) amortised per sample.  ``run()`` uses
H = N // 2, so its cost per input sample does not grow with N for large N.

Classification
~~~~~~~~~~~~~~
The family is "Spectral" because the method locates a periodogram peak; it has
no recursion.  ``family_path`` stays ``monophasic/f3_recursive``: it records
where the file lives, not the algorithm.  Protocols frozen under ``docs/next``
keep the labels they were registered with ("Recursive", O(N²)).

Block mode (latency_type = "block")
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
``run()`` processes the full waveform with 50 % overlap (hop = N/2).
``update()`` accumulates samples into a ring buffer and re-runs the search
every ``hop_size`` samples, returning the most-recent estimate otherwise.

References
----------
.. [1] Kay, S. M. (1993). *Fundamentals of Statistical Signal Processing,
       Vol. I: Estimation Theory*. Prentice Hall. Chapter 8 (ML frequency
       estimation via periodogram).

.. [2] Rife, D. C., & Boorstyn, R. R. (1974). "Single-tone parameter
       estimation from discrete-time observations." *IEEE Trans. Information
       Theory*, 20(5), 591-598. DOI: 10.1109/TIT.1974.1055282

.. [3] Stoica, P., & Moses, R. (2005). *Spectral Analysis of Signals*.
       Prentice Hall. Chapter 3 (nonparametric frequency estimation).
"""

from __future__ import annotations

from collections import deque
from typing import Any

import numpy as np

from openfreqbench.estimators.common.base import BaseEstimator
from openfreqbench.estimators.common.types import (
    EstimatorOutput,
    EstimatorSpec,
    TuningParam,
    TuningSpec,
)
from openfreqbench.estimators.common.validity import (
    frame_support,
    oscillates,
    requires_in_band,
)

_N_COARSE = 64  # coarse-grid evaluation points
_GSS_TOLS = 1e-4  # golden-section stopping tolerance (Hz)
_GSS_MAX = 50  # maximum golden-section iterations


class WindowedLeastSquaresEstimator(BaseEstimator):
    """
    Windowed periodogram-peak frequency estimator (Schuster), ID ``WLS``.

    Uses a coarse grid search followed by golden-section refinement to
    maximise the Schuster periodogram over [f_min, f_max].

    Complexity: O(N) per search, at most 86 criterion evaluations of length N.
    Latency:    ``window_size`` samples.

    The optional ``criterion_policy`` selects the objective that is maximised.
    "periodogram-v1" (default) keeps the historical Schuster periodogram, which
    approximates least squares for a real sinusoid over many cycles.
    "real-ls-v1" uses the exact energy explained by the cosine and sine pair.

    The optional ``validity_policy`` selects the mask of ``update()`` only, never
    the frequency. "legacy-v1" (default) marks every sample once the buffer is
    full, even before the first search. "in-band-v1" requires a completed search
    on a non-constant window, with a criterion that is not flat over the grid and
    has its maximum away from the band edges. It does not test whether a tone
    explains the window, so ramps, decays and tones outside the band can pass.
    "explained-refill-v2" adds that test and requires a refilled window after a
    dropout (#312).
    """

    SPEC = EstimatorSpec(
        name="WLS",
        family="Spectral",
        family_path="monophasic/f3_recursive",
        complexity="O(N)",
        latency_type="block",
        nominal_freq_hz=60.0,
        min_valid_freq_hz=40.0,
        max_valid_freq_hz=80.0,
        is_three_phase=False,
    )

    @classmethod
    def default_config(cls) -> dict[str, Any]:
        return {"fs": 10_000.0, "window_size": 512, "hop_size": 256}

    @classmethod
    def tuning_spec(cls) -> TuningSpec:
        return TuningSpec(
            params=[
                TuningParam(
                    name="window_size",
                    default=512,
                    type="int",
                    values=[128, 256, 512, 1024],
                    description=(
                        "Analysis window length (samples). "
                        "Longer → finer frequency resolution, higher latency."
                    ),
                ),
                TuningParam(
                    name="hop_size",
                    default=256,
                    type="int",
                    values=[64, 128, 256, 512],
                    description=(
                        "Samples between periodogram searches in update(); run() "
                        "always uses window_size/2. "
                        "Smaller → lower output latency, higher CPU cost."
                    ),
                ),
            ],
            objective="RMSE_HZ",
        )

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def reset(self) -> None:
        self._fs: float = float(self._config.get("fs", 10_000.0))
        self._N: int = max(4, int(self._config.get("window_size", 512)))
        self._hop: int = max(1, int(self._config.get("hop_size", 256)))
        policy = self._config.get("criterion_policy", "periodogram-v1")
        if policy not in ("periodogram-v1", "real-ls-v1"):
            raise ValueError(f"Unknown WLS criterion_policy: {policy!r}")
        self._criterion = (
            self._explained_energy if policy == "real-ls-v1" else self._periodogram
        )

        self._requires_in_band = requires_in_band(self._config, "WLS")
        self._refill = frame_support(self._config, self._N)
        self._has_estimate = False
        self._flat_criterion = True

        self._buf: deque[float] = deque(maxlen=self._N)
        self._hop_cnt: int = 0
        self._f_est: float = self.NOMINAL_FREQ_HZ

        # Precompute normalised time index vector for the fixed window size
        self._n_vec: np.ndarray[Any, Any] = np.arange(self._N, dtype=float) / self._fs

    def structural_latency_samples(self) -> int:
        return self._N

    # ── Public interface ───────────────────────────────────────────────────────

    def update(
        self,
        voltage: float | np.ndarray[Any, Any],
        timestamp: float = 0.0,
    ) -> EstimatorOutput:
        self._buf.append(float(np.atleast_1d(voltage)[0]))
        self._hop_cnt += 1
        refilled = self._refill is None or self._refill.push(self._buf[-1])

        if len(self._buf) < self._N:
            return EstimatorOutput(frequency_hz=self._f_est, valid=False)

        if self._hop_cnt >= self._hop:
            self._hop_cnt = 0
            y = np.array(self._buf, dtype=float)
            self._f_est = self._periodogram_search(y)
            # The search is confined to the band. A maximum within its tolerance
            # of an edge means that the criterion still grows outwards.
            inside = (
                self.MIN_VALID_FREQ_HZ + _GSS_TOLS
                < self._f_est
                < self.MAX_VALID_FREQ_HZ - _GSS_TOLS
            )
            self._has_estimate = (
                self._requires_in_band
                and inside
                and not self._flat_criterion
                and oscillates(y)
            )
            if self._refill is not None and self._has_estimate:
                self._has_estimate = self._refill.explains(y, self._f_est, self._fs)
        if not refilled:
            self._has_estimate = False

        return EstimatorOutput(
            frequency_hz=self._f_est,
            valid=self._has_estimate or not self._requires_in_band,
        )

    def run(self, v_array: np.ndarray[Any, Any]) -> np.ndarray[Any, Any]:
        """Batch processing: 50 % overlap sliding-window WLS."""
        self.reset()
        v = np.asarray(v_array, dtype=float)
        n_total = len(v)
        out = np.full(n_total, self.NOMINAL_FREQ_HZ, dtype=float)

        hop = max(1, self._N // 2)

        frame_ends: list[int] = []
        frame_freqs: list[float] = []

        for start in range(0, n_total - self._N + 1, hop):
            frame = v[start : start + self._N]
            f_hat = self._periodogram_search(frame)
            frame_ends.append(start + self._N - 1)
            frame_freqs.append(f_hat)

        if not frame_ends:
            return out

        for j, end_idx in enumerate(frame_ends):
            next_end = frame_ends[j + 1] if j + 1 < len(frame_ends) else n_total
            out[end_idx:next_end] = frame_freqs[j]

        return out

    def _step(self, v_sample: float | np.ndarray[Any, Any]) -> float:
        return self.update(v_sample).frequency_hz

    # ── Internal algorithm ────────────────────────────────────────────────────

    def _periodogram(self, y: np.ndarray[Any, Any], f: float) -> float:
        """Schuster periodogram S(f) = |Σ y[n] e^{-j2πf·n/fs}|² / N."""
        phase = 2.0 * np.pi * f * self._n_vec[: len(y)]
        c = float(np.dot(y, np.cos(phase)))
        s = float(np.dot(y, np.sin(phase)))
        return (c * c + s * s) / len(y)

    def _explained_energy(self, y: np.ndarray[Any, Any], f: float) -> float:
        """Energy of y explained by A cos + B sin, with the exact 2x2 Gram matrix.

        The periodogram replaces that matrix by (N/2)·I, which drops the
        interference between the tone and its negative-frequency image.
        """
        phase = 2.0 * np.pi * f * self._n_vec[: len(y)]
        cos, sin = np.cos(phase), np.sin(phase)
        cc, ss, cs = float(cos @ cos), float(sin @ sin), float(cos @ sin)
        c, s = float(y @ cos), float(y @ sin)
        return (ss * c * c - 2.0 * cs * c * s + cc * s * s) / (cc * ss - cs * cs)

    def _periodogram_search(self, y: np.ndarray[Any, Any]) -> float:
        """Coarse grid + golden-section maximisation of the selected criterion."""
        f_lo = self.MIN_VALID_FREQ_HZ
        f_hi = self.MAX_VALID_FREQ_HZ

        # Coarse search
        f_grid = np.linspace(f_lo, f_hi, _N_COARSE)
        s_grid = np.array([self._criterion(y, f) for f in f_grid])
        # A flat grid has no maximum, as when the energies underflow to zero.
        self._flat_criterion = not bool(np.max(s_grid) > np.min(s_grid))
        i_best = int(np.argmax(s_grid))
        f_best = float(f_grid[i_best])

        # Narrow the search window to ±1 coarse bin
        df_coarse = float(f_grid[1] - f_grid[0])
        a = max(f_lo, f_best - df_coarse)
        b = min(f_hi, f_best + df_coarse)

        # Golden-section maximisation
        gr = (np.sqrt(5.0) - 1.0) / 2.0  # ≈ 0.618
        c_gs = b - gr * (b - a)
        d_gs = a + gr * (b - a)
        Sc = self._criterion(y, c_gs)
        Sd = self._criterion(y, d_gs)

        for _ in range(_GSS_MAX):
            if abs(b - a) < _GSS_TOLS:
                break
            if Sc > Sd:
                b = d_gs
                d_gs = c_gs
                Sd = Sc
                c_gs = b - gr * (b - a)
                Sc = self._criterion(y, c_gs)
            else:
                a = c_gs
                c_gs = d_gs
                Sc = Sd
                d_gs = a + gr * (b - a)
                Sd = self._criterion(y, d_gs)

        f_opt = (a + b) / 2.0
        if not (self.MIN_VALID_FREQ_HZ < f_opt < self.MAX_VALID_FREQ_HZ):
            return self.NOMINAL_FREQ_HZ
        return float(f_opt)
