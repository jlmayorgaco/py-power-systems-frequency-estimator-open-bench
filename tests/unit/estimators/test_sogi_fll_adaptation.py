"""Adaptation rate, equilibrium and ripple of the SOGI loops. Issue #292.

Tests named ``legacy`` characterize the published defaults. They record slow or
biased behaviour so that it cannot change unnoticed. They do not endorse it.
The derivation is in docs/next/FLL292.md.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from openfreqbench.estimators.registry import EstimatorRegistry

FS = 10_000.0
K = 1.414
NORMALIZED = {"adaptation_policy": "normalized-v1"}
LOOPS = ("SOGI_FLL", "DSOGI_FLL")

# Legacy output recorded at origin/main 591d50b, before adaptation_policy.
# Columns: sample, frequency_hz, valid, phase_rad, amplitude_pu.
LEGACY_TRACE = {
    "SOGI_FLL": [
        (0, 59.99999999999999, False, 0.0, 0.5),
        (100, 59.95570073895665, False, 3.767127779646687, 0.8645022576121075),
        (165, 59.95478744402042, False, 6.21566615279518, 0.9996692189029686),
        (166, 59.9671023222632, True, 6.253338308114631, 0.9994369161713522),
        (167, 59.96683014335013, True, 0.007825490340167995, 0.9992142190353246),
        (699, 59.955866385219615, True, 1.1996813655277592, 0.9908183399143338),
        (750, 59.95629020737381, True, 3.121096479286585, 0.8622519504106209),
        (1199, 59.95717559360313, True, 1.1870004262339862, 0.4954581584439689),
    ],
    "DSOGI_FLL": [
        (0, 59.99999999999999, False, 0.0, 0.0),
        (100, 59.98097347314779, False, 3.7687157123681074, 1.0435546775546618),
        (165, 59.98062336249545, False, 6.218344628540617, 1.030509341485997),
        (166, 59.98065096306218, True, 6.256034444446578, 1.031416630581191),
        (167, 59.980680660758054, True, 0.010539207906919756, 1.0324204362737763),
        (699, 59.9856792386931, True, 1.2126483478003642, 1.0091735312494345),
        (750, 59.98684874349107, True, 3.135395269964704, 0.7514323851394907),
        (1199, 59.990688350768465, True, 1.2119229821581428, 0.48705323022316205),
    ],
}


def _run(name, hz, *, amplitude=1.0, start_hz=None, **config):
    voltage = amplitude * np.sin(2 * np.pi * np.cumsum(hz) / FS)
    est = EstimatorRegistry.get(name)(config={"fs": FS, **config})
    if start_hz is not None:
        est._omega = 2 * np.pi * start_hz  # initial condition of the experiment
    return np.array([est.update(float(v)).frequency_hz for v in voltage])


def _time_constant(trace, span=2000):
    """Exponential fit from three equally spaced means of whole cycles."""
    middle = (len(trace) - span) // 2
    first, second, third = (
        trace[i : i + span].mean() for i in (0, middle, len(trace) - span)
    )
    return -middle / FS / math.log((third - second) / (second - first))


@pytest.mark.parametrize("name", LOOPS)
@pytest.mark.parametrize("f", [50.0, 60.0])
def test_legacy_time_constant_is_k_omega_over_gamma(name, f):
    """Legacy characterization: about 8.9 s at 50 Hz and 10.7 s at 60 Hz."""
    trace = _run(name, np.full(50_000, f), start_hz=f + 0.5)[10_000:]
    assert _time_constant(trace) == pytest.approx(K * 2 * np.pi * f / 50, rel=0.05)


@pytest.mark.parametrize("name", LOOPS)
def test_legacy_step_covers_a_small_fraction_in_three_seconds(name):
    """Legacy characterization of the 60 to 59.5 Hz step in the issue."""
    hz = np.where(np.arange(40_000) < 10_000, 60.0, 59.5)
    trace = _run(name, hz)
    equilibrium = {"SOGI_FLL": 58.7251, "DSOGI_FLL": 59.5277}[name]
    start = trace[8_000:10_000].mean()
    moved = (trace[-2_000:].mean() - start) / (equilibrium - start)
    assert moved == pytest.approx(1 - math.exp(-2.9 / 10.5), abs=0.02)


@pytest.mark.parametrize(
    ("name", "f", "expected"),
    [
        ("SOGI_FLL", 50.0, 49.4516),
        ("SOGI_FLL", 60.0, 59.2121),
        ("DSOGI_FLL", 50.0, 50.0165),
        ("DSOGI_FLL", 60.0, 60.0284),
    ],
)
def test_legacy_equilibrium_on_a_constant_tone(name, f, expected):
    """Legacy characterization. A high gamma only shortens the wait."""
    trace = _run(name, np.full(40_000, f), start_hz=f, gamma=1000.0)
    assert trace[-10_000:].mean() == pytest.approx(expected, abs=2e-3)


def test_legacy_sogi_fll_offset_comes_from_the_held_input_sample():
    """The bias follows -k*pi*f^2*Ts/2, so halving Ts halves it."""
    errors = []
    for fs in (10_000.0, 20_000.0):
        n = int(4 * fs)
        voltage = np.sin(2 * np.pi * 60 * np.arange(1, n + 1) / fs)
        est = EstimatorRegistry.get("SOGI_FLL")(config={"fs": fs, "gamma": 1000.0})
        trace = [est.update(float(v)).frequency_hz for v in voltage]
        errors.append(np.mean(trace[-int(fs) :]) - 60)
        assert errors[-1] == pytest.approx(-K * np.pi * 60**2 / fs / 2, rel=0.02)
    assert errors[0] / errors[1] == pytest.approx(2.0, rel=0.02)


def test_legacy_dsogi_second_cell_does_not_affect_the_estimate():
    est = EstimatorRegistry.get("DSOGI_FLL")(config={"fs": FS})
    changed = EstimatorRegistry.get("DSOGI_FLL")(config={"fs": FS})
    for i in range(2_000):
        changed._v_beta = changed._qv_beta = 1e3  # corrupt the second cell
        v = math.sin(2 * np.pi * 61 * i / FS)
        a, b = est.update(v), changed.update(v)
        assert (a.frequency_hz, a.valid) == (b.frequency_hz, b.valid)


def test_legacy_srf_pll_ripple_matches_the_euler_quadrature_error():
    """Euler lags omega*Ts/2 in quadrature. The gain kp turns it into ripple."""
    for kp in (125.0, 62.5):
        trace = _run("SRF_PLL", np.full(20_000, 60.0), kp=kp, ki=kp**2 / 4)[-10_000:]
        assert np.ptp(trace) == pytest.approx(kp * 60 / FS / 2, rel=0.07)
        assert trace.mean() == pytest.approx(60.0, abs=1e-6)


@pytest.mark.parametrize("name", LOOPS)
def test_legacy_default_output_matches_the_recorded_trace(name):
    """Legacy characterization. The tolerance allows for libm rounding."""
    est = EstimatorRegistry.get(name)(config={"fs": FS})
    out = []
    for i in range(1_200):
        v = (1 if i < 700 else 0.5) * math.sin(2 * math.pi * 61 * i / FS)
        v += 0.05 * math.sin(2 * math.pi * 183 * i / FS)
        out.append(est.update(v, i / FS))
    for i, hz, valid, phase, amplitude in LEGACY_TRACE[name]:
        got = out[i]
        assert got.valid is valid
        assert (got.frequency_hz, got.phase_rad, got.amplitude_pu) == pytest.approx(
            (hz, phase, amplitude),
            rel=1e-11,
            abs=1e-11,
        )


@pytest.mark.parametrize("name", LOOPS)
def test_legacy_is_the_default_policy(name):
    hz = np.where(np.arange(5_000) < 2_500, 60.0, 61.0)
    explicit = _run(name, hz, adaptation_policy="legacy-v1")
    assert np.array_equal(_run(name, hz), explicit)
    assert not np.array_equal(explicit, _run(name, hz, **NORMALIZED))


@pytest.mark.parametrize("name", LOOPS)
@pytest.mark.parametrize("f", [45.0, 50.0, 60.0, 63.7])
def test_normalized_policy_is_unbiased_on_a_tone(name, f):
    trace = _run(name, np.full(15_000, f), amplitude=0.4, **NORMALIZED)
    assert np.max(np.abs(trace[-2_000:] - f)) < 1e-6


@pytest.mark.parametrize("name", LOOPS)
@pytest.mark.parametrize("target", [59.5, 61.0])
def test_normalized_policy_follows_a_step(name, target):
    hz = np.where(np.arange(15_000) < 10_000, 60.0, target)
    moved = (_run(name, hz, **NORMALIZED)[10_000:] - 60) / (target - 60)
    assert np.flatnonzero(moved >= 0.632)[0] / FS < 0.04
    assert np.max(np.abs(moved[2_000:] - 1)) < 0.01


@pytest.mark.parametrize("f", [50.0, 60.0])
def test_normalized_gamma_is_the_decay_rate(f):
    """For small gamma the error decays as exp(-gamma*t) at any frequency."""
    trace = _run(
        "DSOGI_FLL",
        np.full(20_000, f),
        start_hz=f + 0.5,
        gamma=2.0,
        **NORMALIZED,
    )
    assert _time_constant(trace[2_000:]) == pytest.approx(0.5, rel=0.03)


@pytest.mark.parametrize("name", LOOPS)
def test_normalized_reset_matches_a_fresh_instance(name):
    # Start away from zero so that a stale previous sample changes the output.
    voltage = np.cos(2 * np.pi * 61 * np.arange(1_000) / FS)
    cls = EstimatorRegistry.get(name)
    config = {"fs": FS, **NORMALIZED}

    def trace(est):
        out = (est.update(float(v), i / FS) for i, v in enumerate(voltage))
        return [(o.frequency_hz, o.valid, o.phase_rad, o.amplitude_pu) for o in out]

    est = cls(config=config)
    first = trace(est)
    est.reset()
    assert trace(est) == first
    assert trace(cls(config=config)) == first


@pytest.mark.parametrize("name", LOOPS)
def test_normalized_step_response_does_not_depend_on_amplitude(name):
    """The energy floor must stay below a 0.02 pu signal."""
    hz = np.where(np.arange(9_000) < 5_000, 60.0, 61.0)
    unit = _run(name, hz, **NORMALIZED)[5_000:]
    small = _run(name, hz, amplitude=0.02, **NORMALIZED)[5_000:]
    assert np.max(np.abs(unit - small)) < 1e-6


@pytest.mark.parametrize("name", LOOPS)
def test_normalized_startup_and_phase_jump_errors_are_flagged_valid(name):
    """Failure case: the validity rule ignores the transients of a fast loop."""
    t = np.arange(10_000) / FS
    voltage = np.sin(2 * np.pi * 60 * t + np.where(t < 0.5, 0, np.pi / 2))
    est = EstimatorRegistry.get(name)(config={"fs": FS, **NORMALIZED})
    out = [est.update(float(v)) for v in voltage]
    error = np.array([abs(o.frequency_hz - 60) for o in out])
    valid = np.array([o.valid for o in out])
    assert valid[5_000:].all()
    assert error[:5_000][valid[:5_000]].max() > 1.0
    assert error[5_000:].max() > 1.0
    assert error[4_000:5_000].max() < 1e-3


def test_normalized_policy_turns_dc_into_ripple():
    """Failure case: the faster loop follows the ripple of a DC component."""
    voltage = 0.1 + np.sin(2 * np.pi * 60 * np.arange(15_000) / FS)
    ripple = {}
    for policy in ("legacy-v1", "normalized-v1"):
        est = EstimatorRegistry.get("DSOGI_FLL")(
            config={"fs": FS, "adaptation_policy": policy},
        )
        trace = [est.update(float(v)).frequency_hz for v in voltage]
        ripple[policy] = np.ptp(trace[-2_000:])
    assert ripple["legacy-v1"] < 0.05
    assert ripple["normalized-v1"] > 1.0


@pytest.mark.parametrize("name", LOOPS)
def test_normalized_policy_loses_lock_during_a_dropout(name):
    """Failure case: the estimate leaves 60 Hz without input, then recovers."""
    voltage = np.sin(2 * np.pi * 60 * np.arange(20_000) / FS)
    voltage[8_000:10_000] = 0.0
    est = EstimatorRegistry.get(name)(config={"fs": FS, **NORMALIZED})
    error = [abs(est.update(float(v)).frequency_hz - 60) for v in voltage]
    assert max(error[8_000:10_000]) > 1.0
    assert max(error[-2_000:]) < 1e-3


@pytest.mark.parametrize("name", LOOPS)
def test_unknown_policy_is_rejected_without_changing_the_config(name):
    cls = EstimatorRegistry.get(name)
    with pytest.raises(ValueError, match="adaptation_policy"):
        cls(config={"adaptation_policy": "other"})
    est = cls(config={"fs": FS})
    with pytest.raises(ValueError, match="adaptation_policy"):
        est.reconfigure({"adaptation_policy": "other", "gamma": 7.0})
    assert est._config["gamma"] == 50.0
