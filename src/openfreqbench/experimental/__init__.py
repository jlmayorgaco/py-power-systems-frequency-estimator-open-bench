"""Opt-in estimator extensions outside the frozen 40-method catalogue."""

from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.experimental.type3 import Type3SOGIPLL


class ExperimentalRegistry(EstimatorRegistry):
    """Build a research candidate by its versioned ID without global registration."""

    _registry = EstimatorRegistry._registry.copy()


ExperimentalRegistry.register(Type3SOGIPLL)

__all__ = ["ExperimentalRegistry", "Type3SOGIPLL"]
