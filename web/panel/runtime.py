"""Small, deterministic browser-worker entry point for the pinned P03 panel."""

from __future__ import annotations

import importlib
import importlib.util
import json
from pathlib import Path
import sys
import types
from typing import Any
from zipfile import ZipFile

import numpy as np
from panel_metrics import score
from panel_signals import BLOCKS, CONDITIONS, array_hash, generate

MODULES = (
    "ekf",
    "esprit",
    "ipdft",
    "koopman",
    "lkf2",
    "pll",
    "prony",
    "ra_ekf",
    "rls",
    "sogi_fll",
    "sogi_pll",
    "tft",
    "tkeo",
    "type3_sogi_pll",
    "ukf",
    "zcd",
)


def _read_specs() -> list[dict[str, Any]]:
    local = Path(__file__).resolve().parent / "specs.json"
    if local.is_file():
        return json.loads(local.read_text(encoding="utf-8"))
    marker = ".zip"
    location = str(__file__)
    end = location.lower().find(marker)
    if end < 0:
        raise RuntimeError("Cannot locate bundled specs.json")
    with ZipFile(location[: end + len(marker)]) as archive:
        return json.loads(archive.read("specs.json"))


_SPECS = _read_specs()
_CLASSES: list[tuple[Any, dict[str, Any]]] | None = None


def _load() -> list[tuple[Any, dict[str, Any]]]:
    global _CLASSES
    if _CLASSES is None:
        loaded = []
        previous_numba = sys.modules.get("numba")
        installed_stub = False
        if previous_numba is None and importlib.util.find_spec("numba") is None:
            stub = types.ModuleType("numba")
            stub.njit = stub.jit = lambda *args, **kwargs: (
                args[0] if args and callable(args[0]) else lambda function: function
            )
            stub.prange = range
            sys.modules["numba"] = stub
            installed_stub = True
        try:
            for module, spec in zip(MODULES, _SPECS, strict=True):
                impl = importlib.import_module(f"estimators.{module}")
                loaded.append(
                    (getattr(impl, spec["estimator_class"]), spec["defaults"]),
                )
        finally:
            if installed_stub:
                sys.modules.pop("numba", None)
        _CLASSES = loaded
    return _CLASSES


def _json_number(value: Any) -> float | None:
    number = float(value)
    return number if np.isfinite(number) else None


def run(case: str, block: int, progress: Any = None, include_plot: bool = True) -> str:
    """Run all 16 pinned methods for one F01-F40 case and zero-based block."""
    if case not in CONDITIONS or not case.startswith("F"):
        raise ValueError("case must be one of F01-F40")
    if type(block) is not int or not 0 <= block < BLOCKS:
        raise ValueError("block must be an integer from 0 through 59")
    t, voltage, reference, _ = generate(case, block)
    if len(t) != 8001:
        raise ValueError("Expected the full 8001-sample panel record")
    predictions = np.full((len(MODULES), len(t)), np.nan, dtype=float)
    failures: list[str] = []
    for i, (estimator, kwargs) in enumerate(_load()):
        if progress is not None:
            progress(MODULES[i])
        try:
            raw = estimator(**kwargs).estimate(t.copy(), voltage.copy())
            if np.ma.isMaskedArray(raw):
                raise ValueError("masked output")
            raw = np.asarray(raw)
            if raw.shape != reference.shape or raw.dtype.kind not in "iuf":
                raise ValueError("invalid method output")
            finite = np.isfinite(raw)
            if not finite.any():
                raise ValueError("no finite estimate")
            predictions[i] = np.where(finite, raw, np.nan)
        except Exception:
            # A method failure is represented by an all-missing row.
            predictions[i] = np.nan
            failures.append(MODULES[i])
    metrics = score(predictions, reference)
    score_data = {
        key: [_json_number(item) for item in values] for key, values in metrics.items()
    }
    indices = np.arange(0, 8001, 20) if include_plot else []
    plot = {
        "t": [(float(t[i]) - 0.3) for i in indices],
        "v": [_json_number(voltage[i]) for i in indices],
        "ref": [_json_number(reference[i]) for i in indices],
        "series": [
            [_json_number(predictions[m, i]) for i in indices]
            for m in range(len(MODULES))
        ],
    }
    result = {
        "case": case,
        "block": block,
        "methods": list(MODULES),
        "input_sha256": array_hash(voltage),
        "scores": score_data,
        "failures": failures,
        "plot": plot if include_plot else None,
    }
    return json.dumps(result, allow_nan=False, separators=(",", ":"))
