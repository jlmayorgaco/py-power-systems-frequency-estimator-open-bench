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


def _validate_candidate(candidate: Any, length: int) -> np.ndarray[Any, Any]:
    if np.ma.isMaskedArray(candidate):
        raise ValueError("masked candidate output")
    try:
        source = np.asarray(candidate, dtype=object)
    except Exception as exc:
        raise ValueError(
            "candidate must be a flat sequence of 8001 frequency samples",
        ) from exc
    if source.shape != (length,):
        raise ValueError("candidate must be a flat sequence of 8001 frequency samples")
    values = np.full(length, np.nan, dtype=np.float64)
    for index, item in enumerate(source):
        if item is None:
            continue
        if isinstance(item, bool | np.bool_) or not isinstance(
            item,
            int | float | np.integer | np.floating,
        ):
            raise ValueError("candidate samples must be real numbers, None or NaN")
        try:
            value = float(item)
        except (OverflowError, ValueError) as exc:
            raise ValueError(
                "candidate sample is outside the supported numeric range",
            ) from exc
        if np.isinf(value) or abs(value) > 1e6:
            raise ValueError("candidate samples must be finite or NaN and within 1e6")
        if np.isfinite(value):
            values[index] = value
    return values


def _candidate_scores(
    predictions: np.ndarray[Any, Any],
    reference: np.ndarray[Any, Any],
    candidate: np.ndarray[Any, Any],
) -> tuple[dict[str, np.ndarray[Any, Any]], np.ndarray[Any, Any]]:
    """Score 17 rows on their shared support while retaining marginal metadata."""
    combined = np.vstack((predictions, candidate))
    shared = np.isfinite(reference) & np.isfinite(combined).all(axis=0)
    common_reference = np.where(shared, reference, np.nan)
    original = score(predictions, reference)
    base_common = score(predictions, common_reference)
    candidate_common = score(np.tile(candidate, (len(MODULES), 1)), common_reference)
    gathered = {
        key: np.append(values, candidate_common[key][0])
        for key, values in base_common.items()
    }
    candidate_only = score(np.tile(candidate, (len(MODULES), 1)), reference)
    for key in gathered:
        if key.endswith("_coverage") or key == "acquisition_ms":
            gathered[key][:-1] = original[key]
            gathered[key][-1] = candidate_only[key][0]
    return gathered, combined


def observations(case: str, block: int) -> np.ndarray[Any, Any]:
    """Return only the 8001 synthetic phase-A voltage samples for a case/block."""
    if case not in CONDITIONS or not case.startswith("F"):
        raise ValueError("case must be one of F01-F40")
    if type(block) is not int or not 0 <= block < BLOCKS:
        raise ValueError("block must be an integer from 0 through 59")
    _, voltage, _, _ = generate(case, block)
    if voltage.shape != (8001,):
        raise ValueError("Expected 8001 voltage samples")
    return voltage


def compiled_filters(bridge: Any) -> Any:
    """Bind the two fixed coefficient sets to this worker's Wasm instance."""
    from coefficients233 import parameters

    prepared = {}
    for name in ("ipdft", "tft"):
        cls, kwargs = _load()[MODULES.index(name)]
        prepared[name] = parameters(name, cls(**kwargs))

    def evaluate(method: str, voltage: Any) -> Any:
        code, weights = prepared[method]
        output = np.asarray(bridge(code, voltage, weights), dtype=np.float64)
        if output.shape != voltage.shape or not np.all(np.isfinite(output)):
            raise ValueError("Invalid block kernel response")
        return output

    return evaluate


def run(
    case: str,
    block: int,
    progress: Any = None,
    include_plot: bool = True,
    candidate: Any = None,
    accelerated: Any = None,
    subspace: Any = None,
    simulation: Any = None,
) -> str:
    """Run all 16 pinned methods for one F01-F40 case and zero-based block."""
    if case not in CONDITIONS or not case.startswith("F"):
        raise ValueError("case must be one of F01-F40")
    if type(block) is not int or not 0 <= block < BLOCKS:
        raise ValueError("block must be an integer from 0 through 59")
    if simulation is None:
        t, voltage, reference, _ = generate(case, block)
    else:
        t = np.arange(8001) / 10000.0
        voltage = np.array(simulation.voltage.to_py(), dtype=np.float64)
        reference = np.array(simulation.reference.to_py(), dtype=np.float64)
        if (
            voltage.shape != t.shape
            or reference.shape != t.shape
            or not np.isfinite([voltage, reference]).all()
        ):
            raise ValueError("Invalid Rust waveform")
    if len(t) != 8001:
        raise ValueError("Expected the full 8001-sample panel record")
    predictions = np.full((len(MODULES), len(t)), np.nan, dtype=float)
    failures: list[str] = []
    for i, (estimator, kwargs) in enumerate(_load()):
        name = MODULES[i]
        use_zcd = simulation is not None and name == "zcd"
        use_filters = accelerated is not None and name in ("ipdft", "tft")
        decomposition = name in ("prony", "esprit", "koopman")
        use_subspace = subspace is not None and decomposition
        if progress is not None:
            progress(name)
        try:
            if use_zcd:
                raw = simulation.zcd(kwargs["nominal_f"], float(t[1] - t[0])).to_py()
            elif use_filters:
                raw = accelerated(name, voltage)
            elif use_subspace:
                raw = subspace(name, voltage)
            elif accelerated is not None and decomposition:
                from hot233 import estimate

                raw = estimate(name, estimator(**kwargs), t, voltage)
            else:
                raw = estimator(**kwargs).estimate(t.copy(), voltage.copy())
            if np.ma.isMaskedArray(raw):
                raise ValueError("masked output")
            raw = np.asarray(raw)
            if raw.shape != reference.shape or raw.dtype.kind not in "iuf":
                raise ValueError("invalid method output")
            if use_subspace and (raw.dtype != np.float64 or np.isinf(raw).any()):
                raise ValueError("Invalid subspace kernel response")
            finite = np.isfinite(raw)
            if not finite.any():
                raise ValueError("no finite estimate")
            predictions[i] = np.where(finite, raw, np.nan)
        except Exception:
            if use_zcd or use_filters or use_subspace:
                raise
            # A method failure is represented by an all-missing row.
            predictions[i] = np.nan
            failures.append(MODULES[i])
    if candidate is None:
        output_predictions = predictions
        methods = list(MODULES)
    else:
        external = _validate_candidate(candidate, len(reference))
        if not np.isfinite(external).any():
            failures.append("Wasm-v1")
        methods = [*MODULES, "Wasm-v1"]
        output_predictions = np.vstack((predictions, external))
    if simulation is not None:
        metrics = {
            key: np.asarray(row, dtype=float)
            for key, row in json.loads(
                simulation.score(output_predictions.ravel()),
            ).items()
        }
    elif candidate is None:
        metrics = score(predictions, reference)
    else:
        metrics, output_predictions = _candidate_scores(
            predictions,
            reference,
            external,
        )
    score_data = {
        key: [_json_number(item) for item in values] for key, values in metrics.items()
    }
    indices = np.arange(0, 8001, 20) if include_plot else []
    plot = {
        "t": [(float(t[i]) - 0.3) for i in indices],
        "v": [_json_number(voltage[i]) for i in indices],
        "ref": [_json_number(reference[i]) for i in indices],
        "series": [
            [_json_number(output_predictions[m, i]) for i in indices]
            for m in range(len(methods))
        ],
    }
    result = {
        "case": case,
        "block": block,
        "methods": methods,
        "input_sha256": array_hash(voltage),
        "scores": score_data,
        "failures": failures,
        "plot": plot if include_plot else None,
    }
    return json.dumps(result, allow_nan=False, separators=(",", ":"))
