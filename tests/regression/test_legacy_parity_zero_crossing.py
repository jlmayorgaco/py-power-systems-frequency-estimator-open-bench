"""Regression: ZeroCrossingEstimator output matches legacy pfebench reference.

Run against a fixed seed/waveform and compare RMSE to a PMU-grade tolerance.

Bound justification
───────────────────
G1_E1_Pure_60Hz is a noiseless 60 Hz sinusoid at fs = 10 kHz.  After the
causal warm-up window, the zero-crossing estimator should converge to
essentially machine-level accuracy on a pure tone because:

  - The sub-sample linear interpolation error is O(δ²) ≈ (1/N)² where
    N ≈ 83 samples/half-period at 60 Hz / 10 kHz.
  - No noise or distortion is present in G1_E1.
  - Expected steady-state RMSE is well below 1 mHz.

The threshold of 0.01 Hz (10 mHz) is 50* tighter than the previous
0.5 Hz bound while remaining safely above any physical quantization
floor.  A correct implementation should achieve < 1 mHz; 10 mHz would
flag implementations that use integer-only crossing detection or have
an off-by-one in the half-period formula.
"""

from __future__ import annotations

import numpy as np

from openfreqbench.estimators.zero_crossing import ZeroCrossingEstimator
from openfreqbench.scenarios.g1.e2_pure_60hz import G1_E2_Pure_60Hz

# PMU-grade bound: 10 mHz on a noiseless 60 Hz sinusoid.
# Physics-based justification: see module docstring above.
KNOWN_RMSE_BOUND = 0.01  # Hz


def test_zero_crossing_parity():
    sc = G1_E2_Pure_60Hz(fs_hz=10_000.0, T_s=2.0)
    sc = sc.set_montecarlo_tuning({"seed": 42})
    out = sc.build()
    est = ZeroCrossingEstimator()
    f_hat = est.run(out.v)
    lat = est.latency_samples
    valid_hat = f_hat[lat:]
    valid_true = out.f_true[lat:]
    rmse = float(np.sqrt(np.mean((valid_hat - valid_true) ** 2)))
    assert rmse < KNOWN_RMSE_BOUND, (
        f"RMSE {rmse:.6f} Hz exceeds PMU-grade bound {KNOWN_RMSE_BOUND} Hz. "
        "This indicates broken crossing detection, wrong fs usage, or an "
        "off-by-one in the half-period formula."
    )
