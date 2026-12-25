"""Every declared tuning value must construct and run (issue #293).

One parameter is varied at a time with the others at their defaults, so
combinations of values are not covered. The 32-sample sine only shows that
nothing raises. It says nothing about accuracy, and estimators with longer
windows do not fill them.
"""

from __future__ import annotations

from importlib.util import find_spec
import math
from typing import Any

import pytest

from openfreqbench.estimators.registry import EstimatorRegistry

FS = 10_000.0
SAMPLES = 32
# Without the dependency these run as inert stubs, so a pass would prove nothing.
OPTIONAL_DEPENDENCIES = {"PI_GRU": "torch"}


def _cases() -> list[Any]:
    cases = []
    for name in EstimatorRegistry.list_names():
        if EstimatorRegistry.is_scaffold(name):
            continue
        module = OPTIONAL_DEPENDENCIES.get(name)
        marks = []
        if module is not None and find_spec(module) is None:
            marks.append(pytest.mark.skip(reason=f"{name} needs the optional {module}"))
        params = EstimatorRegistry.get(name).tuning_spec().params
        # An estimator without tunable parameters is still built with defaults.
        overrides: list[dict[str, Any]] = [
            {p.name: value} for p in params for value in p.generate_grid()
        ] or [{}]
        for override in overrides:
            label = ",".join(f"{key}={value!r}" for key, value in override.items())
            cases.append(
                pytest.param(
                    name,
                    override,
                    marks=marks,
                    id=f"{name}-{label or 'defaults'}",
                ),
            )
    return cases


@pytest.mark.parametrize(("name", "override"), _cases())
def test_tuning_value_constructs_and_runs(
    name: str,
    override: dict[str, Any],
) -> None:
    estimator = EstimatorRegistry.get(name)(config={"fs": FS, **override})
    estimator.reset()
    for n in range(SAMPLES):
        out = estimator.update(math.sin(2.0 * math.pi * 60.0 * n / FS), n / FS)
        # Some estimators catch errors inside update() and return NaN instead.
        assert math.isfinite(out.frequency_hz), f"non-finite output at sample {n}"
