"""Check diagnostic messages and compatibility with the original hierarchy."""

import pytest

from openfreqbench.core.errors import (
    ConfigError,
    ConfigurationError,
    EstimationError,
    OpenFreqBenchError,
    ProfilingError,
)


@pytest.mark.parametrize("kind", [ConfigurationError, EstimationError, ProfilingError])
def test_estimator_context(kind):
    with pytest.raises(OpenFreqBenchError, match="EKF: invalid input") as exc:
        raise kind("invalid input", estimator="EKF")
    assert exc.value.estimator == "EKF"
    assert exc.value.message == "invalid input"
    assert str(kind("missing")) == "missing"
    assert issubclass(ConfigurationError, ConfigError)
