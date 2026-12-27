"""
estimators/monophasic/f3_recursive/rls_vff.py

Recursive Least Squares with Variable Forgetting Factor (RLS-VFF)
===================================================================

Algorithm
---------
Extends the standard fixed-λ RLS AR(2) estimator (see ``rls.py``) by
adapting the forgetting factor each update according to the instantaneous
prediction error:

    λ[n] = λ_min + (1 - λ_min) · exp(-|ε[n]| / sigma_ref)

Interpretation
~~~~~~~~~~~~~~
* Large |ε| (transient, frequency step) → λ → λ_min → fast tracking.
* Small |ε| (steady state, noise-dominated) → λ → 1 → strong averaging.
* sigma_ref is the characteristic error scale separating the two regimes;
  it should be set to the expected RMS prediction error in steady state
  (depends on SNR and nominal amplitude).

The remainder of the algorithm — AR(2) model, regression vector, Kalman-gain
update, frequency extraction, and MA post-filter — is identical to RLS.

References
----------
.. [1] Paleologu, C., Benesty, J., & Ciochina, S. (2008). "A robust variable
       forgetting factor recursive least-squares algorithm for system
       identification." *IEEE Signal Processing Letters*, 15, 597-600.
       DOI: 10.1109/LSP.2008.2005335

.. [2] Leung, S. H., & So, C. F. (2005). "Gradient-based variable forgetting
       factor RLS algorithm in time-varying environments." *IEEE Trans. Signal
       Processing*, 53(8), 3141-3150. DOI: 10.1109/TSP.2005.851110

.. [3] Haykin, S. (2002). *Adaptive Filter Theory* (4th ed.).
       Prentice Hall. Chapter 9.

.. [4] Karimi-Ghartemani, M., Iravani, M. R., & Bhatt, N. (2004).
       "Extraction of three-phase power system fundamental frequency
       using a damped oscillator model." *IEEE Trans. Power Delivery*,
       19(3), 1394-1399.

.. [5] Dash, P. K., Pradhan, A. K., & Panda, G. (1999). "Frequency estimation
       of distorted power systems signals using extended complex Kalman
       filter." *IEEE Trans. Power Delivery*, 14(3), 761-767.
"""

from __future__ import annotations

from collections import deque
import math
from typing import Any

import numpy as np

from openfreqbench.estimators.common.base import BaseEstimator
from openfreqbench.estimators.common.nominal import nominal_frequency
from openfreqbench.estimators.common.types import (
    EstimatorOutput,
    EstimatorSpec,
    TuningParam,
    TuningSpec,
)


class RLSVFFEstimator(BaseEstimator):
    """
    RLS with Variable Forgetting Factor (RLS-VFF) frequency estimator.

    Adapts λ from ``lambda_min`` (during transients) to ≈1 (steady state)
    based on the normalised prediction error magnitude relative to ``sigma_ref``.

    Complexity: O(1) per decimated sample.
    Latency:    ``win_smooth * decim`` samples before first valid output.

    Parameters
    ----------
    fs : float
        Sampling rate (Hz).  Default 10 000 Hz.
    lambda_min : float
        Minimum forgetting factor applied during large transients.
        Must be in (0, 1).  Default 0.90.
    sigma_ref : float
        Reference innovation scale (normalised units).  Innovations larger
        than this drive λ toward ``lambda_min``.  Default 0.10.
    win_smooth : int
        Length of MA post-filter on frequency estimates.  Default 20.
    decim : int
        Decimation factor before RLS update.  Default 50.
    """

    SPEC = EstimatorSpec(
        name="RLS_VFF",
        family="Recursive",
        family_path="monophasic/f3_recursive",
        complexity="O(1)",
        latency_type="causal",
        nominal_freq_hz=60.0,
        min_valid_freq_hz=40.0,
        max_valid_freq_hz=80.0,
        is_three_phase=False,
    )

    @classmethod
    def default_config(cls) -> dict[str, Any]:
        return {
            "fs": 10_000.0,
            "lambda_min": 0.90,
            "sigma_ref": 0.10,
            "win_smooth": 20,
            "decim": 50,
        }

    @classmethod
    def tuning_spec(cls) -> TuningSpec:
        return TuningSpec(
            params=[
                TuningParam(
                    name="lambda_min",
                    default=0.90,
                    type="float",
                    values=[0.80, 0.85, 0.90, 0.95, 0.99],
                    description=(
                        "Minimum forgetting factor applied during large "
                        "prediction errors (transients)."
                    ),
                ),
                TuningParam(
                    name="sigma_ref",
                    default=0.10,
                    type="float",
                    range=(0.01, 1.0, 6),
                    description=(
                        "Reference innovation standard deviation (normalised). "
                        "Set to expected steady-state RMS prediction error."
                    ),
                ),
                TuningParam(
                    name="win_smooth",
                    default=20,
                    type="int",
                    values=[5, 10, 20, 50],
                    description="MA post-filter length for frequency smoothing.",
                ),
                TuningParam(
                    name="decim",
                    default=50,
                    type="int",
                    values=[10, 20, 50, 100],
                    description="Decimation factor before RLS update.",
                ),
            ],
            objective="RMSE_HZ",
        )

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def reset(self) -> None:
        self.NOMINAL_FREQ_HZ = nominal_frequency(self._config, self.SPEC)
        fs: float = float(self._config.get("fs", 10_000.0))
        self._lam_min: float = float(self._config.get("lambda_min", 0.90))
        self._sigma_ref: float = max(1e-6, float(self._config.get("sigma_ref", 0.10)))
        self._smooth_win: int = max(1, int(self._config.get("win_smooth", 20)))
        self._decim: int = max(1, int(self._config.get("decim", 50)))

        self._dt_eff: float = self._decim / fs

        # AR(2) initialisation at nominal frequency
        w0 = 2.0 * math.pi * self.NOMINAL_FREQ_HZ
        a1_init = 2.0 * math.cos(w0 * self._dt_eff)
        self._theta: np.ndarray[Any, Any] = np.array([a1_init, -1.0], dtype=float)

        # RLS covariance — large initial value for fast initialisation
        self._P: np.ndarray[Any, Any] = np.eye(2, dtype=float) * 100.0

        # Shift register: 3 slots so φ = [y[n-1], y[n-2]] after storing y[n]
        self._y_sr: deque[float] = deque([0.0, 0.0, 0.0], maxlen=3)

        self._decim_cnt: int = 0
        self._f_buf: deque[float] = deque(maxlen=self._smooth_win)
        self._last_f: float = self.NOMINAL_FREQ_HZ

    def structural_latency_samples(self) -> int:
        return self._smooth_win * self._decim

    # ── Public interface ───────────────────────────────────────────────────────

    def update(
        self,
        voltage: float | np.ndarray[Any, Any],
        timestamp: float = 0.0,
    ) -> EstimatorOutput:
        z = float(np.atleast_1d(voltage)[0])

        self._decim_cnt += 1
        if self._decim_cnt < self._decim:
            return EstimatorOutput(
                frequency_hz=self._last_f,
                valid=len(self._f_buf) >= self._smooth_win,
            )
        self._decim_cnt = 0

        self._vff_rls_step(z)

        return EstimatorOutput(
            frequency_hz=self._last_f,
            valid=len(self._f_buf) >= self._smooth_win,
        )

    def _step(self, v_sample: float | np.ndarray[Any, Any]) -> float:
        return self.update(v_sample).frequency_hz

    # ── Internal algorithm ────────────────────────────────────────────────────

    def _vff_rls_step(self, z: float) -> None:
        """One VFF-RLS update on a single decimated observation *z*."""
        # Regression vector from previous two decimated observations
        phi = np.array([self._y_sr[-1], self._y_sr[-2]], dtype=float)

        norm = float(np.linalg.norm(phi)) + 1e-12
        phi_n = phi / norm
        d = z / norm

        # Innovation (normalised prediction error)
        y_pred = float(self._theta @ phi_n)
        err = d - y_pred

        # Variable forgetting factor
        lam = self._lam_min + (1.0 - self._lam_min) * math.exp(
            -abs(err) / self._sigma_ref,
        )
        lam = float(np.clip(lam, self._lam_min, 1.0))

        # Kalman gain
        Pphi = self._P @ phi_n
        denom = lam + float(phi_n @ Pphi)
        denom = max(denom, 1e-12)

        K = Pphi / denom
        self._theta = self._theta + K * err

        # Joseph-form covariance update
        IKphi = np.eye(2) - np.outer(K, phi_n)
        self._P = (IKphi @ self._P @ IKphi.T) / lam
        self._P = 0.5 * (self._P + self._P.T)

        # Store current observation
        self._y_sr.append(z)

        # Frequency from â₁ = θ[0] ≈ 2 cos(ω Tₑ)
        a1 = float(np.clip(self._theta[0], -1.9999, 1.9999))
        arg = float(np.clip(a1 / 2.0, -1.0, 1.0))
        try:
            w = math.acos(arg) / self._dt_eff
            f_inst = w / (2.0 * math.pi)
        except ValueError:
            f_inst = self.NOMINAL_FREQ_HZ

        if not math.isfinite(f_inst):
            f_inst = self.NOMINAL_FREQ_HZ
        f_inst = float(np.clip(f_inst, self.MIN_VALID_FREQ_HZ, self.MAX_VALID_FREQ_HZ))

        self._f_buf.append(f_inst)
        if len(self._f_buf) >= self._smooth_win:
            self._last_f = float(np.mean(self._f_buf))
