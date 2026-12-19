"""Load trusted local Python estimators without changing the method registry.

The file runs in the current process. It has full access to the machine and is
not sandboxed. Only load code you trust. Verification must use saved evidence
and must never call this loader.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import hashlib
import math
from pathlib import Path
import sys
from types import ModuleType
from typing import Literal
from uuid import uuid4

import numpy as np
from numpy.typing import NDArray

from openfreqbench.adapters.python_function import python_function, reject_masked

FloatVector = NDArray[np.float64]
Mode = Literal["offline", "streaming"]


@contextmanager
def _module(source: bytes) -> Iterator[ModuleType]:
    # Temporary registration supports constructs such as dataclasses while
    # keeping separate executions independent, even for equal filenames.
    name = f"_openfreqbench_research_{uuid4().hex}"
    module = ModuleType(name)
    sys.modules[name] = module
    try:
        with np.errstate():
            exec(
                compile(source, "<research_method>", "exec", dont_inherit=True),
                module.__dict__,
            )
            yield module
    finally:
        sys.modules.pop(name, None)


def _mode(module: ModuleType) -> Mode:
    names = [name for name in ("estimate", "create") if name in vars(module)]
    if len(names) != 1 or not callable(vars(module)[names[0]]):
        raise ValueError(
            "Expected exactly one callable entry point: estimate or create",
        )
    return "offline" if names[0] == "estimate" else "streaming"


def _vector(value: FloatVector, label: str) -> FloatVector:
    reject_masked(value)
    raw = np.asarray(value)
    if raw.dtype.kind not in "iuf" or raw.ndim != 1 or not raw.size:
        raise ValueError(f"{label} must be a nonempty real 1D vector")
    result = np.array(raw, dtype=np.float64, copy=True)
    if not np.isfinite(result).all():
        raise ValueError(f"{label} must contain finite samples")
    return result


class ResearchMethod:
    """A frozen source snapshot that creates fresh state for every prediction."""

    def __init__(self, source: bytes, mode: Mode) -> None:
        self._source = source
        self.mode = mode
        self.sha256 = hashlib.sha256(source).hexdigest()

    def predict(
        self,
        t_s: FloatVector,
        v_pu: FloatVector,
        fs_hz: float,
        nominal_hz: float,
    ) -> FloatVector:
        """Return aligned Hz estimates, using NaN for unavailable samples.

        Inputs must be finite vectors on the zero-origin sampling grid. The
        candidate receives private observations only. Exceptions propagate.
        """
        if not all(math.isfinite(rate) and rate > 0 for rate in (fs_hz, nominal_hz)):
            raise ValueError(
                "Expected positive finite sampling and nominal frequencies",
            )
        times = _vector(t_s, "t_s")
        voltage = _vector(v_pu, "v_pu")
        if times.shape != voltage.shape or not np.allclose(
            times,
            np.arange(times.size, dtype=np.float64) / fs_hz,
            rtol=0,
            atol=1e-12,
        ):
            raise ValueError("Expected matching samples on a zero-origin regular grid")

        with _module(self._source) as module:
            if _mode(module) != self.mode:
                raise ValueError("Research method entry point changed")
            if self.mode == "offline":
                estimate = module.estimate
                # Reuse the existing function adapter's output and mask checks.
                method = python_function(
                    "Candidate",
                    lambda _t, v: estimate(times.copy(), v),
                )
                values, valid = method.compute(voltage, fs_hz, nominal_hz)
                values[~valid] = np.nan
                result: FloatVector = values.copy()
                return result

            estimator = module.create(fs_hz, nominal_hz)
            update = getattr(estimator, "update", None)
            if not callable(update):
                raise ValueError("create must return an object with a callable update")
            values = np.full(times.size, np.nan, dtype=np.float64)
            for index, (sample, time) in enumerate(zip(voltage, times)):
                value = update(float(sample), float(time))
                if value is None:
                    continue
                reject_masked(value)
                raw = np.asarray(value)
                if raw.ndim != 0 or raw.dtype.kind not in "iuf":
                    raise ValueError("update must return a real Hz scalar or None")
                frequency = float(raw)
                if math.isfinite(frequency):
                    values[index] = frequency
            return values


def load_method(path: Path) -> ResearchMethod:
    """Load a trusted .py file and fingerprint the exact bytes used to run it."""
    if path.suffix.lower() != ".py" or not path.is_file():
        raise ValueError("Expected a local Python file")
    source = path.read_bytes()
    with _module(source) as module:
        mode = _mode(module)
    return ResearchMethod(source, mode)
