"""Run the pinned P03 estimators from Git without Numba (#280).

The 209-v1 loader verifies the source and settings digests. When Numba is not
installed, ``njit`` becomes the identity, so the same Python source runs
interpreted. Nothing is reimplemented and no output is modified.
"""

from __future__ import annotations

from functools import cache
import importlib
import importlib.util
from pathlib import Path
import sys
import tempfile
import types
from typing import Any

import numpy as np
from numpy.typing import NDArray

from openfreqbench.application.panel_protocol import MODULES
from openfreqbench.runners.panel import source

Floats = NDArray[np.float64]


def _identity(*args: Any, **_: Any) -> Any:
    if args and callable(args[0]):
        return args[0]
    return lambda function: function


@cache
def load(repo: Path) -> dict[str, tuple[Any, dict[str, Any]]]:
    """Return class and frozen settings of the 16 controls."""
    if "numba" not in sys.modules and importlib.util.find_spec("numba") is None:
        stub = types.ModuleType("numba")
        stub.njit = stub.jit = _identity  # type: ignore[attr-defined]
        stub.prange = range  # type: ignore[attr-defined]
        sys.modules["numba"] = stub
    with tempfile.TemporaryDirectory(prefix="ofb-p03-") as folder:
        specs = source(repo, Path(folder))
        sys.path.insert(0, folder)
        try:
            classes = {}
            for module, spec in zip(MODULES, specs, strict=True):
                code = importlib.import_module("estimators." + module)
                if Path(code.__file__ or "").parent != Path(folder) / "estimators":
                    raise ValueError("Unexpected module path")
                classes[module] = (
                    getattr(code, spec["estimator_class"]),
                    spec["defaults"],
                )
        finally:
            sys.path.remove(folder)
    return classes


def predict(repo: Path, module: str, t: Floats, v: Floats) -> Floats:
    """Return the delivered frequencies of a new instance."""
    factory, settings = load(repo)[module]
    return np.asarray(factory(**settings).estimate(t.copy(), v.copy()), dtype=float)
