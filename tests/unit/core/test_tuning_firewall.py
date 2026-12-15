"""Unit tests for the tuning/testing scenario firewall (OFB-029)."""

from __future__ import annotations

from typing import ClassVar
import warnings

import pytest

from openfreqbench.core.errors import TuningFirewallError
from openfreqbench.scenarios.registry import ScenarioRegistry

# ── check_tuning_allowed ──────────────────────────────────────────────────────


def test_tuning_scenario_allowed():
    """A registered tuning scenario must not raise."""
    tuning = ScenarioRegistry.list_tuning_names()
    if not tuning:
        pytest.skip("No tuning scenarios registered")
    ScenarioRegistry.check_tuning_allowed(tuning[0])  # must not raise


def test_testing_scenario_raises():
    """A testing scenario must raise TuningFirewallError."""
    testing = ScenarioRegistry.list_testing_names()
    if not testing:
        pytest.skip("No testing scenarios registered")
    with pytest.raises(TuningFirewallError):
        ScenarioRegistry.check_tuning_allowed(testing[0])


def test_testing_scenario_override_warns():
    """allow_test_scenarios=True must emit a UserWarning and not raise."""
    testing = ScenarioRegistry.list_testing_names()
    if not testing:
        pytest.skip("No testing scenarios registered")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        ScenarioRegistry.check_tuning_allowed(testing[0], allow_test_scenarios=True)
    assert any(issubclass(w.category, UserWarning) for w in caught)


def test_error_message_lists_tuning_scenarios():
    testing = ScenarioRegistry.list_testing_names()
    if not testing:
        pytest.skip("No testing scenarios registered")
    with pytest.raises(TuningFirewallError, match="tuning"):
        ScenarioRegistry.check_tuning_allowed(testing[0])


def test_firewall_does_not_affect_list_methods():
    """list_tuning_names and list_testing_names must be disjoint."""
    tuning = set(ScenarioRegistry.list_tuning_names())
    testing = set(ScenarioRegistry.list_testing_names())
    assert tuning.isdisjoint(testing)


# ── TuningRunner firewall integration ─────────────────────────────────────────


def test_tuning_runner_raises_on_test_scenario():
    """TuningRunner.run must raise TuningFirewallError for testing scenarios."""
    import numpy as np

    from openfreqbench.tuning.grid_search import TuningRunner

    testing = ScenarioRegistry.list_testing_names()
    if not testing:
        pytest.skip("No testing scenarios registered")

    runner = TuningRunner()
    v = np.zeros(100)
    f_true = np.full(100, 60.0)

    with pytest.raises(TuningFirewallError):
        # Provide a fake estimator with no tuning params so the firewall
        # is hit before any expensive computation.
        class _FakeEst:
            NAME = "fake"
            _params: ClassVar[dict[str, object]] = {}

            def tuning_ranges(self):
                return []

            def run(self, v):
                return f_true

            def set_params(self, **kw):
                pass

            def default_config(self):
                return {}

        runner.run(_FakeEst(), v, f_true, scenario_id=testing[0])


def test_tuning_runner_allows_tuning_scenario():
    """TuningRunner.run must not raise for a valid tuning scenario."""
    import numpy as np

    from openfreqbench.tuning.grid_search import TuningRunner

    tuning = ScenarioRegistry.list_tuning_names()
    if not tuning:
        pytest.skip("No tuning scenarios registered")

    runner = TuningRunner()
    v = np.zeros(100)
    f_true = np.full(100, 60.0)

    class _FakeEst:
        NAME = "fake"
        _params: ClassVar[dict[str, object]] = {}

        def tuning_ranges(self):
            return []

        def run(self, v):
            return f_true.copy()

        def set_params(self, **kw):
            pass

        def default_config(self):
            return {}

    # Must not raise
    runner.run(_FakeEst(), v, f_true, scenario_id=tuning[0])
