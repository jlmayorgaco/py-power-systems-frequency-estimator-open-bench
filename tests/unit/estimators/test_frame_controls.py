"""Test the sealed frame contract independently of the existing sampled methods."""

import logging

import numpy as np
import pytest

from openfreqbench.core.errors import EstimationError
from openfreqbench.core.pmu_frames import PMU_Input
from openfreqbench.estimators.base import EstimatorBase, profile_frame
from openfreqbench.estimators.frame_spectral import FFTPeakEstimator, GoertzelEstimator


def frame(frequency):
    t = np.arange(1000) / 10000
    return PMU_Input(0.05, tuple(np.sin(2 * np.pi * frequency * t)))


def test_configuration_and_external_measurement(caplog):
    with pytest.raises(TypeError):
        EstimatorBase()
    est = FFTPeakEstimator()
    signal = frame(60.0)
    with pytest.raises(RuntimeError):
        est.update(signal)
    est.configure(fs_hz=10000, window_size=1000)
    assert est.alg_latency_s == pytest.approx(0.04995)
    with pytest.raises(AttributeError):
        est.misspelled_gain = 0.0
    seen = []
    with caplog.at_level(logging.DEBUG, logger="openfreqbench.estimators.base"):
        result = profile_frame(est, signal, resource_hook=seen.append)
    assert seen == [result] and result.t_wall_ns > 0 and result.t_cpu_ns >= 0
    assert "wall_ns" in caplog.text and "cpu_ns" in caplog.text
    assert result.output.samples[0] == pytest.approx(60, abs=1e-3)
    est.reset()
    assert est.estimate(signal) == result.output


@pytest.mark.parametrize("kind", [FFTPeakEstimator, GoertzelEstimator])
def test_unresolved_and_wrong_length_frames(kind):
    est = kind()
    est.configure(fs_hz=10000, window_size=1000)
    with pytest.raises(ValueError, match="1000"):
        est.update(PMU_Input(0.01, (1, 2, 3)))
    with pytest.raises(EstimationError):
        est.estimate(PMU_Input(0.05, (0.0,) * 1000))


@pytest.mark.parametrize("frequency", [59.0, 59.5, 60.0, 60.5, 61.0])
def test_goertzel_off_bin(frequency):
    method = GoertzelEstimator()
    method.configure(fs_hz=10000, window_size=1000)
    value = method.update(frame(frequency))
    assert value.t_delivery is None and value.samples[0] == pytest.approx(
        frequency,
        abs=1e-3,
    )
