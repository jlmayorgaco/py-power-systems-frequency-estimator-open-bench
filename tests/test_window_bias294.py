"""Nominal-tone bias of RDFT, FFTPeak and WLS against window length (#294)."""

from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
import pytest
from scripts.window_bias294 import FS, measure

from openfreqbench.estimators.monophasic.f2_window.fft_peak import FFTPeakEstimator
from openfreqbench.estimators.monophasic.f3_recursive.rdft import (
    RDFTEstimator,
    integer_cycle_window,
)
from openfreqbench.estimators.monophasic.f3_recursive.windowed_ls import (
    WindowedLeastSquaresEstimator,
)

EVIDENCE = Path(__file__).parents[1] / "docs/next/evidencia/ventanas-294.csv"
HANN = {"interpolation_policy": "hann-three-point-v1"}
REAL_LS = {"criterion_policy": "real-ls-v1"}
CYCLES = {"window_policy": "nominal-cycles-v1"}


def parabola_bias(d: float) -> float:
    """Bias in bins of a parabola through three large-N Hann magnitudes."""
    return 3 * d / (4 * (1 - d * d)) - d


@pytest.mark.parametrize(
    ("method", "nominal", "bias", "rmse", "ptp"),
    [
        ("RDFT", 50.0, 0.1233, 8.5086, 23.5468),
        ("RDFT", 60.0, 0.0, 11.0570, 31.5027),
        ("FFTPeak", 50.0, 0.5982, 0.6044, 0.2425),
        ("FFTPeak", 60.0, -0.3448, 0.3448, 0.0038),
        ("WLS", 50.0, -0.0403, 0.7463, 2.0920),
        ("WLS", 60.0, 0.0086, 0.6030, 1.6804),
    ],
)
def test_legacy_defaults_keep_their_known_bias(
    method: str,
    nominal: float,
    bias: float,
    rmse: float,
    ptp: float,
) -> None:
    """Characterization of legacy output, NOT a statement that it is correct."""
    row = measure(method, nominal, {})
    assert row["valid_fraction"] == 1.0  # the bias is never flagged
    assert row["bias_hz"] == pytest.approx(bias, abs=1e-3)
    assert row["rmse_hz"] == pytest.approx(rmse, abs=1e-3)
    assert row["peak_to_peak_hz"] == pytest.approx(ptp, abs=1e-3)


def test_committed_table_matches_the_code() -> None:
    """Recompute every row of the note, including the stress signals."""
    with EVIDENCE.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 180
    for expected in rows:
        config: dict[str, object] = {}
        if expected["options"] != "default":
            for item in expected["options"].split(";"):
                key, value = item.split("=")
                config[key] = int(value) if value.isdigit() else value
        actual = measure(
            expected["method"],
            float(expected["nominal_hz"]),
            config,
            expected["signal"],
        )
        latency = int(expected["structural_latency_samples"])
        assert actual["structural_latency_samples"] == latency
        for key in (
            "valid_fraction",
            "bias_hz",
            "rmse_hz",
            "peak_to_peak_hz",
            "out_of_band_fraction",
            "raw_rmse_hz",
        ):
            if expected[key] == "":
                assert actual[key] is None
            else:
                assert actual[key] == pytest.approx(float(expected[key]), abs=1e-4)


@pytest.mark.parametrize("d", [-0.45, -0.2, 0.072, 0.3, 0.5])
def test_hann_magnitudes_separate_both_interpolators(d: float) -> None:
    n = 4096
    tone = np.exp(2j * np.pi * (500 + d) * np.arange(n) / n)
    magnitudes = np.abs(np.fft.fft(tone * np.hanning(n)))[499:502]
    legacy = FFTPeakEstimator()._interpolate(*magnitudes)
    exact = FFTPeakEstimator(config=HANN)._interpolate(*magnitudes)
    assert legacy - d == pytest.approx(parabola_bias(d), abs=1e-3)
    assert exact == pytest.approx(d, abs=1e-3)


@pytest.mark.parametrize("nominal", [50.0, 60.0])
@pytest.mark.parametrize("window", [1024, 2048])
def test_parabola_bias_explains_fft_offset(nominal: float, window: int) -> None:
    position = nominal * window / FS
    expected = parabola_bias(position - round(position)) * FS / window
    legacy = measure("FFTPeak", nominal, {"window_size": window})
    fixed = measure("FFTPeak", nominal, {"window_size": window, **HANN})
    assert legacy["bias_hz"] == pytest.approx(expected, abs=0.003)
    assert fixed["rmse_hz"] < 0.003


def test_hann_policy_fails_when_the_image_shares_the_main_lobe() -> None:
    """Failure case: one 50 Hz cycle per window defeats the isolated-tone model."""
    row = measure("FFTPeak", 50.0, {"window_size": 200, **HANN})
    assert row["valid_fraction"] == 1.0
    assert row["rmse_hz"] > 10


def test_valid_hides_out_of_band_estimates() -> None:
    """Characterization of legacy behaviour: replaced outputs stay valid."""
    # At 60 Hz the FFTPeak fallback equals the truth and scores zero error.
    legacy = measure("FFTPeak", 60.0, {"window_size": 128})
    hann = measure("FFTPeak", 60.0, {"window_size": 128, **HANN})
    assert legacy["valid_fraction"] == hann["valid_fraction"] == 1.0
    assert legacy["out_of_band_fraction"] > 0.6
    assert hann["out_of_band_fraction"] > 0.4
    assert legacy["rmse_hz"] < hann["rmse_hz"]
    assert legacy["raw_rmse_hz"] > hann["raw_rmse_hz"]
    # No frame delivers an estimate, so the RMSE is only 60 - 50.
    row = measure("FFTPeak", 50.0, {"window_size": 256})
    assert row["out_of_band_fraction"] == 1.0
    assert row["rmse_hz"] == 10.0
    # RDFT holds its previous output instead.
    row = measure("RDFT", 50.0, {})
    assert row["valid_fraction"] == 1.0
    assert row["out_of_band_fraction"] == pytest.approx(0.16, abs=1e-3)


def test_hann_batch_waits_for_a_complete_frame() -> None:
    tone = np.sin(2 * np.pi * 50 * np.arange(1200) / FS)
    estimator = FFTPeakEstimator(config=HANN)
    np.testing.assert_array_equal(estimator.run(tone[:100]), np.full(100, 60.0))
    batch = estimator.run(tone)
    estimator.reset()
    online = [estimator.update(float(v)).frequency_hz for v in tone]
    np.testing.assert_allclose(online, batch, rtol=0, atol=1e-12)


@pytest.mark.parametrize("nominal", [50.0, 60.0])
@pytest.mark.parametrize("window", [128, 256, 512])
def test_real_least_squares_removes_the_oscillation(
    nominal: float,
    window: int,
) -> None:
    legacy = measure("WLS", nominal, {"window_size": window})
    exact = measure("WLS", nominal, {"window_size": window, **REAL_LS})
    assert legacy["rmse_hz"] > 0.5
    assert exact["rmse_hz"] < 1e-4


def test_real_criterion_matches_an_independent_least_squares_fit() -> None:
    estimator = WindowedLeastSquaresEstimator(config={"window_size": 256, **REAL_LS})
    y = np.random.default_rng(294).normal(size=256)
    for frequency in (40.0, 57.3, 80.0):
        phase = 2 * np.pi * frequency * np.arange(256) / FS
        basis = np.column_stack((np.cos(phase), np.sin(phase)))
        fit = basis @ np.linalg.lstsq(basis, y, rcond=None)[0]
        assert estimator._criterion(y, frequency) == pytest.approx(fit @ fit)


def test_real_least_squares_remains_sensitive_to_dc() -> None:
    """Failure case: the model has no constant term."""
    assert measure("WLS", 60.0, REAL_LS, "dc_0.1")["rmse_hz"] > 0.2


@pytest.mark.parametrize("nominal", [50.0, 60.0])
def test_nominal_cycles_are_exact_only_at_nominal(nominal: float) -> None:
    assert measure("RDFT", nominal, CYCLES)["rmse_hz"] < 1e-6
    # Failure case: 1 Hz away the window no longer spans whole cycles.
    assert measure("RDFT", nominal, CYCLES, "offset_1hz")["rmse_hz"] > 0.5


def test_integer_cycle_window() -> None:
    assert integer_cycle_window(FS, 50.0, 1) == 200
    assert integer_cycle_window(FS, 60.0, 3) == 500
    assert integer_cycle_window(FS, 60.0, np.int64(3)) == 500
    for cycles in (True, 3.0):
        with pytest.raises(TypeError):
            integer_cycle_window(FS, 60.0, cycles)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="not a whole number"):
        integer_cycle_window(FS, 60.0, 1)
    for args in ((FS, 0.0, 3), (FS, 5000.0, 3), (np.inf, 60.0, 3), (FS, 60.0, 0)):
        with pytest.raises(ValueError):
            integer_cycle_window(*args)


def test_rdft_phase_averaging_trades_ripple_for_undeclared_delay() -> None:
    """Characterization of legacy behaviour after a step from 60 to 59.5 Hz."""
    frequency = np.where(np.arange(6000) < 3000, 60.0, 59.5)
    voltage = np.sin(2 * np.pi * np.cumsum(frequency) / FS)
    errors = {}
    for average in (8, 500):
        estimator = RDFTEstimator(config={"window_size": 500, "phase_avg": average})
        assert estimator.structural_latency_samples() == 500
        errors[average] = estimator.run(voltage)[3000:] - 59.5
    ripple = {k: np.sqrt(np.mean(e[-1000:] ** 2)) for k, e in errors.items()}
    assert ripple[8] == pytest.approx(0.3483, abs=1e-3)
    assert ripple[500] == pytest.approx(0.0030, abs=1e-3)
    # The averaged output is still outside ±0.05 Hz after the declared latency.
    assert np.flatnonzero(np.abs(errors[500]) > 0.05)[-1] + 1 == 766


@pytest.mark.parametrize(
    ("cls", "config"),
    [
        (RDFTEstimator, {"window_policy": "unknown"}),
        (FFTPeakEstimator, {"interpolation_policy": "unknown"}),
        (WindowedLeastSquaresEstimator, {"criterion_policy": "unknown"}),
    ],
)
def test_unknown_policies_are_rejected(
    cls: type[RDFTEstimator | FFTPeakEstimator | WindowedLeastSquaresEstimator],
    config: dict[str, str],
) -> None:
    with pytest.raises(ValueError, match="Unknown"):
        cls(config=config)
    assert not set(config) & set(cls.default_config())
