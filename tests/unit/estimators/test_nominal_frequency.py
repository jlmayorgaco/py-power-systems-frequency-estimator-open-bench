"""Opt-in ``nominal_hz`` of the estimators fixed at 60 Hz (#340)."""

from __future__ import annotations

from typing import Any
import warnings

import numpy as np
import pytest

from openfreqbench.adapters.freshness import collect_stream, find_declaration
from openfreqbench.estimators.common.types import EstimatorOutput
from openfreqbench.estimators.registry import EstimatorRegistry

FS = 10_000
WITHOUT = {"LKF"}  # #341 added the key to the other Kalman filters
ALREADY = {"SOGI_PLL", "TFT", "DynamicPhasor", "RDFT"}
# These deliver the state after its first update, about 2e-6 Hz from the start.
KALMAN = {"EKF_Freq", "RAEKF", "UKF", "CKF", "Adaptive_EKF"}
METHODS = EstimatorRegistry.list_names()
ADDED = [name for name in METHODS if name not in WITHOUT | ALREADY]
# SRF_PLL and DDSRF_PLL are left out: on this tone their phase capture dominates.
LOOPS = ("SOGI_FLL", "DSOGI_FLL", "EPLL", "ANF")


def build(name: str, **config: Any) -> Any:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # PI_GRU without PyTorch or weights
        return EstimatorRegistry.build(name, {"fs": float(FS), **config})


def first_answer_tolerance(name: str) -> float:
    return 1e-5 if name in KALMAN else 1e-9


def tone(hz: float = 52.0, peak: float = 1.0, samples: int = 1500) -> Any:
    return peak * np.sin(2 * np.pi * hz * np.arange(samples) / FS + 0.7)


def outputs(estimator: Any, record: Any) -> Any:
    rows = []
    for i, sample in enumerate(record.tolist()):
        o: EstimatorOutput = estimator.update(sample, i / FS)
        rows.append(
            (o.frequency_hz, o.valid, o.phase_rad, o.amplitude_pu, o.rocof_hz_s),
        )
    return np.array(rows, dtype=float)


@pytest.mark.parametrize("name", METHODS)
def test_explicit_60_equals_the_omitted_key(name: str) -> None:
    plain, explicit = build(name), build(name, nominal_hz=60.0)
    assert outputs(plain, tone()).tobytes() == outputs(explicit, tone()).tobytes()
    assert plain.structural_latency_samples() == explicit.structural_latency_samples()


@pytest.mark.parametrize("name", ADDED)
def test_the_key_stays_out_of_defaults_and_tuning(name: str) -> None:
    cls = EstimatorRegistry.get(name)
    assert "nominal_hz" not in cls.default_config()
    assert "nominal_hz" not in {p.name for p in cls.tuning_spec().params}
    assert cls.SPEC.nominal_freq_hz == cls.NOMINAL_FREQ_HZ == 60.0


@pytest.mark.parametrize("name", ADDED)
def test_the_nominal_is_delivered_without_an_estimate(name: str) -> None:
    first = build(name, nominal_hz=50.0).update(0.0, 0.0)
    assert first.frequency_hz == pytest.approx(50.0, abs=first_answer_tolerance(name))
    assert first.valid is (name == "Baseline_Passthrough")


@pytest.mark.parametrize("name", ADDED)
def test_instances_do_not_share_the_nominal(name: str) -> None:
    build(name, nominal_hz=50.0)
    after = build(name).update(0.0, 0.0).frequency_hz
    assert after == pytest.approx(60.0, abs=first_answer_tolerance(name))


@pytest.mark.parametrize("name", ADDED)
def test_reset_repeats_the_first_run(name: str) -> None:
    estimator = build(name, nominal_hz=50.0)
    first = outputs(estimator, tone())
    outputs(estimator, tone(71.0, 1.2, 137))  # Leaves partly filled buffers.
    estimator.reset()
    assert outputs(estimator, tone()).tobytes() == first.tobytes()


@pytest.mark.parametrize("name", ADDED)
def test_reconfigure_restores_the_default(name: str) -> None:
    estimator = build(name, nominal_hz=50.0)
    outputs(estimator, tone(samples=137))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        estimator.reconfigure({"nominal_hz": 60.0})
    assert (
        outputs(estimator, tone()).tobytes() == outputs(build(name), tone()).tobytes()
    )


@pytest.mark.parametrize("value", [39.9, 80.1, 0.0, float("nan")])
@pytest.mark.parametrize("name", ADDED)
def test_a_nominal_outside_the_band_is_rejected(name: str, value: float) -> None:
    with pytest.raises(ValueError, match="nominal_hz"):
        build(name, nominal_hz=value)


@pytest.mark.parametrize("name", ["SOGI_PLL", "RDFT"])
def test_two_older_methods_accept_a_nominal_outside_the_band(name: str) -> None:
    """Existing behaviour, not an endorsement: the answer is wrong and marked valid."""
    found = outputs(build(name, nominal_hz=30.0), tone(50.4, samples=5000))
    assert found[-1, 1] == 1
    assert abs(found[-1, 0] - 50.4) > 3


@pytest.mark.parametrize("name", ["TFT", "DynamicPhasor"])
def test_the_other_older_methods_reject_it(name: str) -> None:
    with pytest.raises(ValueError, match="Nominal frequency"):
        build(name, nominal_hz=30.0)


@pytest.mark.parametrize("name", ["SOGI_FLL", "DSOGI_FLL", "ZeroCrossing"])
def test_rejected_reconfiguration_keeps_the_live_config(name: str) -> None:
    estimator = build(name)
    with pytest.raises(ValueError, match="nominal_hz"):
        estimator.reconfigure({"nominal_hz": 5.0})
    assert "nominal_hz" not in estimator._config


@pytest.mark.parametrize("name", LOOPS)
def test_the_loops_start_closer_with_the_given_nominal(name: str) -> None:
    record, part = tone(50.0), slice(400, 700)
    given = outputs(build(name, nominal_hz=50.0), record)[part, 0]
    omitted = outputs(build(name), record)[part, 0]
    assert np.abs(given - 50).mean() < np.abs(omitted - 50).mean()


@pytest.mark.parametrize(("name", "cycles"), [("SRF_PLL", 2), ("EPLL", 2), ("ANF", 3)])
def test_the_startup_mask_counts_cycles_of_the_nominal(name: str, cycles: int) -> None:
    assert build(name, nominal_hz=50.0).structural_latency_samples() == cycles * 200


def test_ddsrf_averages_one_cycle_of_the_nominal() -> None:
    assert build("DDSRF_PLL")._win == 167
    assert build("DDSRF_PLL", nominal_hz=50.0)._win == 200


def test_srf_tracks_beyond_the_integrator_limit_of_the_nominal() -> None:
    """The integrator stops at nominal +-20 Hz and the proportional term adds the rest."""
    found = build("SRF_PLL", nominal_hz=50.0)
    values = outputs(found, tone(76.0, samples=8000))[-2000:, 0]
    assert found._ui == pytest.approx(2 * np.pi * 20)
    assert values.mean() == pytest.approx(76, abs=0.1)


def test_an_unmeasured_tkeo_answer_equals_the_nominal() -> None:
    """Limit: on a weak tone the error only shrinks because the answer changes."""
    for nominal in (50.0, 60.0):
        found = outputs(build("TKEO_DESA2", nominal_hz=nominal), tone(49.3, 0.2))
        assert found[-1, 1] == 1
        assert set(found[:, 0]) == {nominal}


def test_baseline_prefers_the_shared_name() -> None:
    both = build("Baseline_Passthrough", f_nom=60.0, nominal_hz=50.0)
    assert both.update(0.0).frequency_hz == 50.0
    assert build("Baseline_Passthrough", f_nom=50.0).update(0.0).frequency_hz == 50.0


def test_goertzel_freshness_uses_the_given_nominal() -> None:
    estimator = build("Goertzel", nominal_hz=50.0)
    record, times = np.zeros(1100), np.arange(1100) / FS
    kind, declaration = find_declaration(estimator)
    assert kind == "adapter" and declaration is not None
    found = collect_stream(estimator, record, times, declaration)
    assert "updated" not in set(found.trace.state)
