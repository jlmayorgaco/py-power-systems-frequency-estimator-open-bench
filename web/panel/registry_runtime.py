"""NumPy-only entry point for the separate registry matrix browser panel."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import numpy as np

from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.scenarios.matrix import build_case

_PLAYBACK = "G4_E18_Chamorro_Event"
_CASE7_SHA256 = "504305c01e2facb09aa2db8311ea1eae378d7fba26a974fdf9e2dade7afeae2c"
try:
    from _registry_catalog import PROFILE as _PROFILE
except ImportError:
    _profile_path = Path(__file__).with_name("registry_catalog.json")
    if not _profile_path.is_file():
        _profile_path = (
            Path(__file__).resolve().parents[2] / "docs/next/protocols/catalog238.json"
        )
    _PROFILE = json.loads(_profile_path.read_text(encoding="utf-8"))
_METHODS = tuple(sorted(_PROFILE["methods"]))
_SCENARIOS = tuple(sorted(_PROFILE["scenarios"]))


def catalog() -> str:
    """Return the frozen registry IDs and explicit browser exclusions as JSON."""
    unsupported = {
        "PI_GRU": "requires the pinned local numeric PI-GRU artifact, diagnostic only",
        _PLAYBACK: "requires the exact locally supplied archived Case 7 CSV; observational only, no independent reference",
    }
    availability = {}
    for scenario in _SCENARIOS:
        case = _PROFILE["scenarios"][scenario]
        cells = {}
        for method in _METHODS:
            if scenario == _PLAYBACK:
                status, reason = "unavailable", unsupported[scenario]
            elif method == "PI_GRU":
                status, reason = "unavailable", unsupported[method]
            elif case["reference_kind"] != "analytic":
                status, reason = "observed", "no independent reference"
            elif _PROFILE["methods"][method]["spec"].get("is_three_phase", False):
                status, reason = "unavailable", "incompatible channels"
            elif method == "Baseline_Passthrough":
                status, reason = "negative-control", None
            else:
                status, reason = "feasible", None
            cells[method] = status
            if reason:
                unsupported[f"{scenario}|{method}"] = reason
        availability[scenario] = cells
    return json.dumps(
        {
            "schema": "registry-wasm-239-v1",
            "diagnostic": True,
            "policy": "catalog238 first-event phase-A segment; seeds 40124+zero-based block; no shift; independent and common-support RMSE",
            "methods": list(_METHODS),
            "scenarios": list(_SCENARIOS),
            "availability": availability,
            "unsupported": unsupported,
        },
        sort_keys=True,
        separators=(",", ":"),
    )


def _predict(
    name: str,
    times: np.ndarray,
    voltage: np.ndarray,
    fs: float,
    nominal: float,
):
    defaults = EstimatorRegistry.get(name).default_config()
    settings = {"fs": fs}
    if "nominal_hz" in defaults or name == "RDFT":
        settings["nominal_hz"] = nominal
    if "f_nom" in defaults:
        settings["f_nom"] = nominal
    if name == "PI_GRU":
        from gru_web import load_model, predict

        hz, mask = predict(load_model(), voltage, window_size=100, hop_size=100)
        return np.where(mask, hz, np.nan), 100, None
    predictions = np.full(len(voltage), np.nan)
    if EstimatorRegistry.is_scaffold(name):
        return predictions, None, "unimplemented"
    estimator = EstimatorRegistry.build(name, config=settings)
    latency = int(estimator.structural_latency_samples())
    for i, (t, v) in enumerate(zip(times.tolist(), voltage.tolist(), strict=True)):
        output = estimator.update(v, t)
        if output.valid:
            if not math.isfinite(output.frequency_hz):
                raise ValueError("Non-finite output marked valid")
            predictions[i] = output.frequency_hz
    return (
        predictions,
        latency,
        "no valid estimates" if not np.isfinite(predictions).any() else None,
    )


def _case7_observations(playback_path: str, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """Load the approved Case 7 source and reproduce the matrix preprocessing."""
    from pathlib import Path

    from openfreqbench.scenarios.matrix import build_case

    source = Path(playback_path)
    raw = source.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != _CASE7_SHA256:
        raise ValueError("unapproved Case 7 playback bytes")
    built = build_case(_PLAYBACK, seed, source)
    fs = float(built.state.fs_hz)
    voltage = np.asarray(built.v[:, 0], dtype=np.float64)
    times = np.asarray(built.t, dtype=np.float64)
    factor = round(fs / 10000.0)
    if factor < 2 or not math.isclose(fs / factor, 10000.0):
        raise ValueError("Case 7 rate must decimate exactly to 10 kHz")

    # SciPy firwin(20*factor+1, 1/factor, window=("kaiser", 5.0))
    # normalized to unity DC, followed by zero-state causal lfilter and [::factor].
    taps = 20 * factor + 1
    alpha = (taps - 1) / 2.0
    positions = np.arange(taps, dtype=np.float64) - alpha
    cutoff = 1.0 / factor
    kernel = cutoff * np.sinc(cutoff * positions) * np.kaiser(taps, 5.0)
    kernel /= kernel.sum()
    filtered = np.convolve(voltage, kernel, mode="full")[: len(voltage)][::factor]
    times = times[::factor]
    fs /= factor
    cut = round(0.1 * fs)
    base = math.sqrt(2.0 * float(np.mean(filtered[:cut] ** 2)))
    if not math.isfinite(base) or base <= 0 or cut >= len(filtered):
        raise ValueError("insufficient Case 7 calibration support")
    normalized_voltage = np.ascontiguousarray(filtered[cut:] / base, dtype=np.float64)
    normalized_times = np.ascontiguousarray(times[cut:], dtype=np.float64)
    if len(normalized_times) != 39001 or not np.isfinite(normalized_voltage).all():
        raise ValueError("unexpected Case 7 observation segment")
    return normalized_times, normalized_voltage


def run(
    case: str,
    block: int,
    methods: list[str] | None = None,
    playback_path: str | None = None,
) -> str:
    """Evaluate one registry block, optionally using the approved local Case 7 CSV."""
    if case not in _SCENARIOS:
        raise ValueError("unknown scenario ID")
    if type(block) is not int or not 0 <= block < 60:
        raise ValueError("block must be an integer from 0 through 59")
    requested = list(_METHODS if methods is None else methods)
    if (
        not requested
        or len(set(requested)) != len(requested)
        or any(name not in _METHODS for name in requested)
    ):
        raise ValueError("methods must be unique registered IDs")
    seed = 40124 + block
    if case == _PLAYBACK:
        if playback_path is None:
            return json.dumps(
                {
                    "case": case,
                    "block": block,
                    "seed": seed,
                    "methods": requested,
                    "samples": 0,
                    "input_sha256": None,
                    "reference_kind": "unavailable",
                    "common_samples": 0,
                    "common_first_sample": None,
                    "common_last_sample": None,
                    "results": [
                        {
                            "method": name,
                            "status": "unavailable",
                            "reason": "requires the exact locally supplied archived Case 7 CSV",
                            "latency_samples": None,
                            "valid_samples": 0,
                            "valid_fraction": 0.0,
                            "scored_samples": 0,
                            "rmse_hz": None,
                            "common_samples": 0,
                            "common_rmse_hz": None,
                            "common_first_sample": None,
                            "common_last_sample": None,
                        }
                        for name in requested
                    ],
                },
                allow_nan=False,
                separators=(",", ":"),
            )
        times, voltage = _case7_observations(playback_path, seed)
        input_hash = hashlib.sha256(times.tobytes() + voltage.tobytes()).hexdigest()
        results = []
        for name in requested:
            status, reason, latency = "observed", None, None
            y = np.full(len(times), np.nan)
            try:
                if name == "PI_GRU" and not Path("/tmp/pi-gru.npz").is_file():
                    status, reason = (
                        "unavailable",
                        "requires the pinned local numeric PI-GRU artifact, diagnostic only",
                    )
                elif EstimatorRegistry.get(name).SPEC.is_three_phase:
                    status, reason = "unavailable", "incompatible channels"
                else:
                    y, latency, reason = _predict(name, times, voltage, 10000.0, 50.0)
                    if reason == "unimplemented":
                        status = "unavailable"
                    elif reason == "no valid estimates":
                        status = "invalid"
            except Exception as exc:
                status, reason = "method_error", type(exc).__name__
                y = np.full(len(times), np.nan)
            valid = int(np.isfinite(y).sum())
            results.append(
                {
                    "method": name,
                    "status": status,
                    "reason": reason,
                    "latency_samples": latency,
                    "valid_samples": valid,
                    "valid_fraction": float(valid / len(times)),
                    "scored_samples": 0,
                    "rmse_hz": None,
                    "common_samples": 0,
                    "common_rmse_hz": None,
                    "common_first_sample": None,
                    "common_last_sample": None,
                },
            )
        return json.dumps(
            {
                "case": case,
                "block": block,
                "seed": seed,
                "methods": requested,
                "samples": len(times),
                "input_sha256": input_hash,
                "reference_kind": "unavailable",
                "common_samples": 0,
                "common_first_sample": None,
                "common_last_sample": None,
                "results": results,
            },
            allow_nan=False,
            separators=(",", ":"),
        )
    meta = _PROFILE["scenarios"][case]
    built = build_case(case, seed)
    start = int(meta["first"])
    stop = min(start + 8001, len(built.t))
    times = np.ascontiguousarray(built.t[start:stop], dtype=np.float64)
    voltage = np.ascontiguousarray(built.v[start:stop, 0], dtype=np.float64)
    reference = np.ascontiguousarray(built.f_true[start:stop], dtype=np.float64)
    if len(times) not in (8000, 8001) or not np.isfinite(voltage).all():
        raise ValueError("unexpected case observation window")
    input_hash = hashlib.sha256(times.tobytes() + voltage.tobytes()).hexdigest()
    traces: list[np.ndarray] = []
    records = []
    scored_common = np.isfinite(reference)
    for name in requested:
        status, reason, latency = "scored", None, None
        try:
            if meta["reference_kind"] != "analytic":
                status, reason = "observed", "no independent reference"
                y = np.full(len(times), np.nan)
            elif name == "PI_GRU" and not Path("/tmp/pi-gru.npz").is_file():
                status, reason = (
                    "unavailable",
                    "requires the pinned local numeric PI-GRU artifact, diagnostic only",
                )
                y = np.full(len(times), np.nan)
            elif (
                name != "Baseline_Passthrough"
                and EstimatorRegistry.get(name).SPEC.is_three_phase
            ):
                status, reason = "unavailable", "incompatible channels"
                y = np.full(len(times), np.nan)
            else:
                y, latency, reason = _predict(
                    name,
                    times,
                    voltage,
                    float(meta["descriptor"]["fs_hz"]),
                    float(meta["nominal"]),
                )
                if reason == "unimplemented":
                    status = "unavailable"
                elif reason == "no valid estimates":
                    status = "invalid"
                else:
                    scored_common &= np.isfinite(y)
        except Exception as exc:
            status, reason = "method_error", type(exc).__name__
            y = np.full(len(times), np.nan)
        traces.append(y)
        mask = np.isfinite(y) & np.isfinite(reference)
        rmse = (
            float(np.sqrt(np.mean(np.square(y[mask] - reference[mask]))))
            if mask.any()
            else None
        )
        records.append(
            {
                "method": name,
                "status": status,
                "reason": reason,
                "latency_samples": latency,
                "valid_samples": int(np.isfinite(y).sum()),
                "valid_fraction": float(np.isfinite(y).mean()),
                "scored_samples": int(mask.sum()),
                "rmse_hz": rmse,
            },
        )
    common_samples = (
        int(scored_common.sum())
        if records and all(row["status"] == "scored" for row in records)
        else 0
    )
    common_indices = np.flatnonzero(scored_common)
    first = int(common_indices[0]) if common_samples else None
    last = int(common_indices[-1]) if common_samples else None
    for row, y in zip(records, traces, strict=True):
        mask = scored_common & np.isfinite(y)
        row["common_samples"] = common_samples if row["status"] == "scored" else 0
        row["common_rmse_hz"] = (
            float(np.sqrt(np.mean(np.square(y[mask] - reference[mask]))))
            if row["status"] == "scored" and common_samples
            else None
        )
        row["common_first_sample"] = first if row["status"] == "scored" else None
        row["common_last_sample"] = last if row["status"] == "scored" else None
    return json.dumps(
        {
            "case": case,
            "block": block,
            "seed": seed,
            "methods": requested,
            "samples": len(times),
            "input_sha256": input_hash,
            "reference_kind": meta["reference_kind"],
            "common_samples": common_samples,
            "common_first_sample": first,
            "common_last_sample": last,
            "results": records,
        },
        allow_nan=False,
        separators=(",", ":"),
    )
