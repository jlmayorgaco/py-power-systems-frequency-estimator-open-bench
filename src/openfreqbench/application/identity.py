"""Canonical scientific identities independent of paths, timestamps and workers."""

from dataclasses import asdict
import hashlib
import json
from typing import Any

import numpy as np

from openfreqbench.application.paired import EventCase, Prediction
from openfreqbench.application.protocol import EvaluationProtocol

UNITS = {"t_s": "s", "v_pu": "pu", "reference_hz": "Hz", "frequency_hz": "Hz"}


def digest(value: object) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def array_id(array: np.ndarray[Any, Any] | None) -> str | None:
    if array is None:
        return None
    kind = "bool" if array.dtype.kind == "b" else "<f8"
    data = np.ascontiguousarray(array, dtype=kind)
    return digest([kind, data.shape, hashlib.sha256(data.data).hexdigest()])


def prediction_id(
    case: EventCase,
    method: dict[str, Any],
    *,
    backend: str,
    code: str,
    weights: str | None = None,
) -> str:
    return digest(
        {
            "schema": "prediction-v1",
            "signal": case.signal_sha256(),
            "fs": case.fs_hz,
            "nominal_hz": case.nominal_hz,
            "method": method,
            "backend": backend,
            "code": code,
            "weights": weights,
            "mode": "regular-1ch",
            "input_units": ["s", "pu"],
        },
    )


def evaluation_id(
    case: EventCase,
    prediction: Prediction,
    prediction_key: str,
    protocol: EvaluationProtocol,
) -> str:
    return digest(
        {
            "schema": "evaluation-v1",
            "prediction": prediction_key,
            "values": array_id(prediction.frequency_hz),
            "mask": array_id(prediction.valid),
            "reference": array_id(case.reference_hz),
            "event_s": case.event_s,
            "units": UNITS,
            "protocol": asdict(protocol),
        },
    )
