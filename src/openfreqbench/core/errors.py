"""Domain exceptions for openfreqbench."""

from __future__ import annotations


class OpenFreqBenchError(Exception):
    """Base exception."""


class ContextualError(OpenFreqBenchError):
    """Failure with an optional estimator identifier."""

    def __init__(self, message: str, *, estimator: str | None = None):
        self.estimator = estimator
        self.message = message
        super().__init__(f"{estimator}: {message}" if estimator else message)


class EstimationError(ContextualError):
    """An estimator failed to produce a prediction."""


class ProfilingError(ContextualError):
    """A measurement failed independently of the estimator output."""


class RegistryError(OpenFreqBenchError):
    """Raised when a registry lookup fails."""


class ConfigError(ContextualError):
    """Raised for invalid benchmark configuration."""


class ConfigurationError(ConfigError):
    """An invalid configuration, compatible with existing ConfigError handlers."""


class NumericalError(OpenFreqBenchError):
    """Raised when a metric computation fails due to bad data."""


class ParityError(OpenFreqBenchError):
    """Raised when numerical parity check fails against pfebench reference."""


class TuningFirewallError(OpenFreqBenchError):
    """Raised when tuning code attempts to evaluate on a reserved testing scenario.

    The tuning/testing split is a methodological firewall: hyperparameter
    optimisation must never see the testing scenarios, or zero-shot
    generalisation claims become invalid.

    To override (e.g. for ablations), pass ``allow_test_scenarios=True`` to
    the tuning runner.  This emits a loud warning and is intentionally
    inconvenient.
    """
