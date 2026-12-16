"""Analytic and timing controls for the four causal classical methods."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray
import pytest

from openfreqbench.estimators.common.base import BaseEstimator
from openfreqbench.estimators.registry import EstimatorRegistry

FS = 10_000
METHODS = ("Prony", "ESPRIT", "MUSIC", "Hilbert_IF")
TOLERANCE_HZ = {"Prony": 1e-8, "ESPRIT": 1e-8, "MUSIC": 1e-4, "Hilbert_IF": 0.002}


def _read(
    estimator: BaseEstimator,
    v: NDArray[np.float64],
    fs: float = FS,
) -> tuple[NDArray[np.float64], NDArray[np.bool_]]:
    readings = [estimator.update(float(x), k / fs) for k, x in enumerate(v)]
    return (
        np.array([r.frequency_hz for r in readings]),
        np.array([r.valid for r in readings]),
    )


@pytest.mark.parametrize("name", METHODS)
@pytest.mark.parametrize("fs", [FS, 1_000])
@pytest.mark.parametrize("hz", [50.0, 57.375, 60.0, 63.125])
def test_tone_latency_coverage_and_signed_error(name: str, fs: int, hz: float) -> None:
    estimator = EstimatorRegistry.build(name, {"fs": fs})
    latency = 64 * (fs // 1000) + 10 - 1 if name == "Hilbert_IF" else 511
    assert estimator.structural_latency_samples() == latency
    assert estimator.SPEC.latency_type == "causal"
    t = np.arange(2_000) / fs
    v = 0.83 * np.sin(2 * np.pi * hz * t + 0.37)
    estimate, valid = _read(estimator, v, fs)
    assert np.isfinite(estimate).all()
    np.testing.assert_array_equal(valid, np.arange(len(v)) >= latency)
    assert np.max(np.abs(estimate[valid] - hz)) < TOLERANCE_HZ[name]
    np.testing.assert_array_equal(estimator.run(v[:, None]), estimate)


@pytest.mark.parametrize("name", METHODS)
def test_analytic_ramp_and_sample_hold(name: str) -> None:
    estimator = EstimatorRegistry.build(name)
    latency = estimator.latency_samples
    hop = 16 if name == "Hilbert_IF" else 32
    k = np.arange(5_000)
    t = k / FS
    v = 0.83 * np.sin(2 * np.pi * (56 * t + 4 * t**2) + 0.37)
    estimate, valid = _read(estimator, v)
    assert np.all(valid[latency:])
    # The ramp's analytic frequency is 56 + 8t. Compare at each frame
    # midpoint and check zero-order hold on the unshifted publication grid.
    end = k[valid] - (k[valid] - latency) % hop
    np.testing.assert_array_equal(estimate[valid], estimate[end])
    midpoint = (end - latency / 2) / FS
    assert np.max(np.abs(estimate[valid] - (56 + 8 * midpoint))) < 0.04


@pytest.mark.parametrize("name", METHODS)
def test_prefix_causality_reset_and_abrupt_disturbance(name: str) -> None:
    estimator = EstimatorRegistry.build(name, {"hop_size": 23})
    change = 1_131
    t = np.arange(2_500) / FS
    v = np.sin(2 * np.pi * 50 * t)
    disturbed = v.copy()
    disturbed[change:] = 0.4 * np.sin(2 * np.pi * 62.5 * t[change:] + 1.2)
    original, original_valid = _read(estimator, v)
    estimator.reset()
    estimator.reset()
    estimate, valid = _read(estimator, disturbed)
    np.testing.assert_array_equal(estimate[:change], original[:change])
    np.testing.assert_array_equal(valid[:change], original_valid[:change])
    np.testing.assert_array_equal(estimator.run(disturbed[:change]), original[:change])
    assert original_valid[change - 1]
    assert abs(original[change - 1] - 50) < TOLERANCE_HZ[name]
    latency = estimator.latency_samples
    assert not valid[:latency].any()
    assert valid[latency]
    for k in np.flatnonzero((np.arange(len(v)) - latency) % 23):
        if k:
            assert (estimate[k], valid[k]) == (estimate[k - 1], valid[k - 1])
    settled = change + latency + 22
    assert np.all(valid[settled:])
    assert np.max(np.abs(estimate[settled:] - 62.5)) < TOLERANCE_HZ[name]


@pytest.mark.parametrize("name", METHODS)
def test_bad_sample_invalidates_hold_until_fresh_frame(name: str) -> None:
    estimator = EstimatorRegistry.build(name)
    length = estimator.latency_samples + 1
    v = np.cos(2 * np.pi * 53 * np.arange(length) / FS)
    assert _read(estimator, v)[1][-1]
    for voltage, timestamp in [
        (np.nan, 0.0),
        (-np.inf, 0.0),
        (np.inf, 0.0),
        (0.5, np.nan),
    ]:
        result = estimator.update(voltage, timestamp)
        assert not result.valid and result.is_finite
        estimate, valid = _read(estimator, v)
        assert not valid[:-1].any() and valid[-1]
        assert abs(estimate[-1] - 53) < TOLERANCE_HZ[name]


@pytest.mark.parametrize("name", METHODS)
def test_degenerate_and_out_of_band_frames_do_not_report_nominal(name: str) -> None:
    estimator = EstimatorRegistry.build(name)
    t = np.arange(1_024) / FS
    for v in (
        np.zeros_like(t),
        np.full_like(t, -0.82),
        np.where(t == 0.05, 1.0, 0.0),
        1e-15 * np.sin(2 * np.pi * 60 * t),
        np.sin(2 * np.pi * 90 * t),
        np.sin(2 * np.pi * 940 * t),  # Aliases to 60 Hz at a 10-sample lag.
    ):
        estimator.reset()
        estimate, valid = _read(estimator, v)
        assert not valid.any()
        assert np.isfinite(estimate).all()
    estimator.reset()
    estimate, valid = _read(estimator, 1e200 * np.sin(2 * np.pi * 54 * t))
    assert valid[-1] and abs(estimate[-1] - 54) < TOLERANCE_HZ[name]
    _, valid = _read(estimator, np.zeros_like(t))
    assert not valid[-1]


@pytest.mark.parametrize("name", METHODS)
def test_noisy_tone_and_secondary_component(name: str) -> None:
    t = np.arange(3_200) / FS
    fundamental = 0.83 * np.sin(2 * np.pi * 57.375 * t + 0.37)
    noise = np.random.default_rng(196).normal(0, 0.005, len(t))
    estimator = EstimatorRegistry.build(name)
    estimate, valid = _read(estimator, fundamental + noise)
    assert np.all(valid[estimator.latency_samples :])
    assert np.max(np.abs(estimate[valid] - 57.375)) < 0.06

    if name == "ESPRIT":
        estimator.reconfigure({"model_order": 4})
    else:
        estimator.reset()
    second = 0.2 * np.sin(2 * np.pi * 160 * t - 0.2)
    estimate, valid = _read(estimator, fundamental + second)
    assert np.all(valid[estimator.latency_samples :])
    assert np.max(np.abs(estimate[valid] - 57.375)) < TOLERANCE_HZ[name]


@pytest.mark.parametrize("name", METHODS)
def test_reconfigure_resets_window_for_a_damped_tone(name: str) -> None:
    estimator = EstimatorRegistry.build(name)
    t = np.arange(2_000) / FS
    assert _read(estimator, np.cos(2 * np.pi * 55 * t))[1][-1]
    if name == "Hilbert_IF":
        estimator.reconfigure({"fir_order": 127, "smoothing_win": 5})
        length = 128 * 10 + 5
    else:
        params = {"window_size": 256, "model_order": 2}
        if name == "MUSIC":
            params.update(model_order=1, n_freq_bins=512)
        estimator.reconfigure(params)
        length = 256
    assert estimator.latency_samples == length - 1
    damped = 0.83 * np.exp(-3 * t) * np.sin(2 * np.pi * 63.125 * t + 0.37)
    estimate, valid = _read(estimator, damped)
    np.testing.assert_array_equal(valid, np.arange(len(t)) >= length - 1)
    assert np.max(np.abs(estimate[valid] - 63.125)) < 0.001


@pytest.mark.parametrize("name", ["Prony", "ESPRIT", "MUSIC"])
def test_failed_decomposition_withholds_exactly_one_hop(
    name: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    estimator = EstimatorRegistry.build(name)
    v = np.sin(2 * np.pi * 51 * np.arange(576) / FS)
    assert _read(estimator, v[:512])[1][-1]

    def fail(*args: object, **kwargs: object) -> None:
        raise np.linalg.LinAlgError("did not converge")

    with monkeypatch.context() as patch:
        patch.setattr(np.linalg, "lstsq" if name == "Prony" else "eigh", fail)
        _, valid = _read(estimator, v[512:544])
    assert valid[:-1].all() and not valid[-1]
    estimate, valid = _read(estimator, v[544:])
    assert not valid[:-1].any() and valid[-1]
    assert abs(estimate[-1] - 51) < TOLERANCE_HZ[name]


@pytest.mark.parametrize("name", METHODS)
@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("fs", np.nan),
        ("fs", 160),
        ("hop_size", 0),
        ("hop_size", 1.5),
        ("hop_size", 1024),
    ],
)
def test_reject_invalid_sampling_or_cadence(name: str, key: str, value: float) -> None:
    with pytest.raises(ValueError, match=key):
        EstimatorRegistry.build(name, {key: value})


@pytest.mark.parametrize(
    ("name", "key", "value"),
    [
        ("Prony", "model_order", 1),
        ("Prony", "model_order", 11),
        ("Prony", "window_size", 31),
        ("ESPRIT", "model_order", 1),
        ("ESPRIT", "model_order", 16),
        ("ESPRIT", "window_size", 512.5),
        ("MUSIC", "model_order", 0),
        ("MUSIC", "model_order", 8),
        ("MUSIC", "n_freq_bins", 2),
        ("MUSIC", "n_freq_bins", 65_536),
        ("Hilbert_IF", "fir_order", 64),
        ("Hilbert_IF", "fir_order", 1),
        ("Hilbert_IF", "smoothing_win", 0),
        ("Hilbert_IF", "smoothing_win", True),
        ("Hilbert_IF", "fs", 190.0),
    ],
)
def test_reject_invalid_solver_configuration(name: str, key: str, value: float) -> None:
    with pytest.raises(ValueError, match=key):
        EstimatorRegistry.build(name, {key: value})
