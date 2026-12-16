"""Synthetic same-input pilot for SOGI-PLL, SOGI-FLL, and SRF-PLL."""

import math

import numpy as np
import pytest

from openfreqbench.estimators.monophasic.f0_pll.sogi_fll import SOGIFLLEstimator
from openfreqbench.estimators.monophasic.f0_pll.sogi_pll import SOGIPllEstimator
from openfreqbench.estimators.monophasic.f0_pll.srf_pll import SRFPLLEstimator
from openfreqbench.estimators.registry import EstimatorRegistry

FS_HZ = 10_000.0
IMPLEMENTATIONS = (SOGIPllEstimator, SOGIFLLEstimator, SRFPLLEstimator)


def _run(estimator_class, voltage: np.ndarray):
    estimator = estimator_class(config={"fs": FS_HZ})
    outputs = [
        estimator.update(float(sample), timestamp=index / FS_HZ)
        for index, sample in enumerate(voltage)
    ]
    return (
        np.array([output.frequency_hz for output in outputs]),
        np.array([output.valid for output in outputs], dtype=bool),
        estimator.structural_latency_samples(),
    )


def _summary(values, valid, truth, time, start_s, stop_s):
    window = (time >= start_s) & (time < stop_s)
    selected = window & valid & np.isfinite(values)
    errors = values[selected] - truth[selected]
    return (
        int(selected.sum()),
        float(np.sqrt(np.mean(errors**2))),
        float(np.mean(errors)),
    )


def test_implementation_ids_and_startup_masks_are_distinct_from_algorithm_names():
    assert SOGIPllEstimator.SPEC.name == "SOGI_PLL"
    assert SOGIFLLEstimator.SPEC.name == "SOGI_FLL"
    assert SRFPLLEstimator.SPEC.name == "SRF_PLL"
    assert EstimatorRegistry.get("SOGI_PLL") is SOGIPllEstimator
    assert not EstimatorRegistry.is_scaffold("SOGI_PLL")

    time = np.arange(20_000, dtype=float) / FS_HZ
    signal = np.sin(2 * np.pi * 60.0 * time)
    for cls in IMPLEMENTATIONS:
        values, valid, startup_samples = _run(cls, signal)
        assert np.flatnonzero(valid)[0] == startup_samples
        assert valid.sum() == len(time) - startup_samples
        assert np.all(np.isfinite(values))


@pytest.mark.parametrize("delta_hz", [-1.0, 1.0])
def test_both_step_signs_against_same_input_and_constant_nominal_counterexample(
    delta_hz,
    record_property,
):
    time = np.arange(30_000, dtype=float) / FS_HZ
    event_s = 1.0
    truth = np.where(time < event_s, 60.0, 60.0 + delta_hz)
    phase = 2 * np.pi * (60.0 * time + delta_hz * np.maximum(time - event_s, 0.0))
    voltage = np.sin(phase)
    results = {}

    for cls in IMPLEMENTATIONS:
        values, valid, startup_samples = _run(cls, voltage)
        summary = _summary(values, valid, truth, time, 2.0, 3.0)
        results[cls.SPEC.name] = summary
        record_property(f"{cls.SPEC.name}_step_{delta_hz:+g}_valid", summary[0])
        record_property(f"{cls.SPEC.name}_step_{delta_hz:+g}_rmse_hz", summary[1])
        record_property(f"{cls.SPEC.name}_step_{delta_hz:+g}_bias_hz", summary[2])
        record_property(f"{cls.SPEC.name}_startup_delay_s", startup_samples / FS_HZ)

    pll = results["SOGI_PLL"]
    srf = results["SRF_PLL"]
    assert pll[0] == 10_000 and pll[1] < 0.05 and abs(pll[2]) < 0.05
    assert srf[0] == 10_000 and srf[1] < 0.2 and abs(srf[2]) < 0.2
    # A constant nominal output misses the target by the full step magnitude.
    constant_nominal_rmse_hz = abs(delta_hz)
    assert constant_nominal_rmse_hz > 0.5
    assert constant_nominal_rmse_hz >= 10 * pll[1]


def test_phase_jump_response_is_measured_on_the_same_trace(record_property):
    time = np.arange(30_000, dtype=float) / FS_HZ
    event_s, jump_rad = 1.0, math.pi / 4
    truth = np.full(time.shape, 60.0)
    phase = 2 * np.pi * 60.0 * time + jump_rad * (time >= event_s)
    voltage = np.sin(phase)

    recovered_by_method = {}
    for cls in IMPLEMENTATIONS:
        values, valid, startup_samples = _run(cls, voltage)
        transient = _summary(values, valid, truth, time, event_s, event_s + 0.2)
        recovered = _summary(values, valid, truth, time, 2.0, 3.0)
        recovered_by_method[cls.SPEC.name] = recovered
        record_property(f"{cls.SPEC.name}_phase_jump_transient_rmse_hz", transient[1])
        record_property(f"{cls.SPEC.name}_phase_jump_recovered_rmse_hz", recovered[1])
        record_property(f"{cls.SPEC.name}_phase_jump_recovered_bias_hz", recovered[2])
        record_property(f"{cls.SPEC.name}_startup_delay_s", startup_samples / FS_HZ)
        assert recovered[0] == 10_000
    assert recovered_by_method["SOGI_PLL"][1] < 0.05
