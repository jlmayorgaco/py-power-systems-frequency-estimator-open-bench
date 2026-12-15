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
import pytest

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


def _samplewise(estimator, samples: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    outputs = [estimator.update(float(sample)) for sample in samples]
    return (
        np.array([item.frequency_hz for item in outputs]),
        np.array([item.valid for item in outputs]),
    )


@pytest.mark.parametrize("signal", ["tone", "noise_and_spurious", "alternating"])
def test_run_matches_samplewise_updates(signal: str):
    fs = 10_000.0
    time = np.arange(0.5 * fs) / fs
    if signal == "tone":
        samples = np.sin(2 * np.pi * 60.0 * time + 0.37)
    elif signal == "noise_and_spurious":
        rng = np.random.default_rng(904)
        samples = np.sin(2 * np.pi * 60.0 * time + 0.21) + 0.08 * rng.normal(
            size=len(time),
        )
        # Add short polarity reversals that create spurious crossings near true crossings.
        for index in range(200, len(samples), 417):
            samples[index : index + 2] *= -1
    else:
        samples = np.resize(np.array([-1.0, 1.0, -1.0, 1.0]), len(time))

    config = {"fs": fs, "filter_win": 5}
    samplewise_f, valid = _samplewise(ZeroCrossingEstimator(config=config), samples)
    block_f = ZeroCrossingEstimator(config=config).run(samples)

    np.testing.assert_array_equal(block_f, samplewise_f)
    # Validity is exposed by update(), not by run(); all same-index outputs are the
    # same estimator calls, so this also records where the stream becomes valid.
    assert valid.dtype == np.bool_
    assert np.any(valid)


def test_state_is_preserved_across_block_boundary_and_loss_is_detectable():
    fs = 10_000.0
    samples = np.sin(2 * np.pi * 60.0 * np.arange(0.4 * fs) / fs + 0.41)
    split = 1379
    config = {"fs": fs, "filter_win": 5}

    whole = ZeroCrossingEstimator(config=config).run(samples)
    streamed = ZeroCrossingEstimator(config=config)
    first, _ = _samplewise(streamed, samples[:split])
    second, _ = _samplewise(streamed, samples[split:])
    np.testing.assert_array_equal(np.concatenate((first, second)), whole)

    # A block adapter that resets before the second chunk loses the previous
    # crossing timestamp, so it must diverge until a later crossing is observed.
    reset_between_blocks = ZeroCrossingEstimator(config=config)
    first, _ = _samplewise(reset_between_blocks, samples[:split])
    reset_between_blocks.reset()
    second, _ = _samplewise(reset_between_blocks, samples[split:])
    assert not np.array_equal(np.concatenate((first, second)), whole)
