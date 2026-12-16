"""Objective-specific tuning records and explicit selected-policy provenance."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
import hashlib
import json
import math
from typing import Any, Literal

import numpy as np

from openfreqbench.application.identity import digest

Policy = Literal["default", "fixed", "artifact_tuned", "oracle"]
Direction = Literal["minimize", "maximize"]


@dataclass(frozen=True)
class TuningObjective:
    name: str
    metric: str
    unit: str
    direction: Direction
    budget: int
    tie_break: str = "score_then_canonical_parameters"

    def __post_init__(self) -> None:
        if not all(value.strip() for value in (self.name, self.metric, self.unit)):
            raise ValueError("Objective requires a name, metric, and unit")
        if type(self.budget) is not int or self.budget < 1:
            raise ValueError("Objective budget must be positive")
        if self.tie_break != "score_then_canonical_parameters":
            raise ValueError("Unsupported tie-break rule")


M1_RMSE_HZ = TuningObjective("m1_rmse_hz", "m1_rmse_hz", "Hz", "minimize", 20)
M5_TRIP_RISK_S = TuningObjective(
    "m5_trip_risk_s",
    "m5_trip_risk_s",
    "s",
    "minimize",
    20,
)


@dataclass(frozen=True)
class CandidateResult:
    parameters: tuple[tuple[str, Any], ...]
    scores: tuple[tuple[int, float | None], ...]
    score: float | None
    status: Literal["ok", "failed"]
    error_type: str | None = None
    diagnostic: str | None = None


@dataclass(frozen=True)
class ObjectiveArtifact:
    objective: TuningObjective
    search_sha256: str
    tuning_seeds: tuple[int, ...]
    evaluation_seeds: tuple[int, ...]
    candidates: tuple[CandidateResult, ...]
    selected_parameters: tuple[tuple[str, Any], ...]
    selected_score: float
    weights_sha256: str
    capture_signals: bool


@dataclass(frozen=True)
class TuningSelection:
    policy: Policy
    parameters: tuple[tuple[str, Any], ...]
    weights_sha256: str
    objective: str | None
    confirmatory_eligible: bool
    artifact_sha256: str | None


@dataclass(frozen=True)
class TraceSelection:
    trace: Any
    trace_sha256: str
    origin: Literal["captured", "reconstructed"]
    reconstruction_id: str | None
    capture_signals: bool


def _params(value: Mapping[str, Any]) -> tuple[tuple[str, Any], ...]:
    if not value:
        raise ValueError("Parameter set must not be empty")
    return tuple(sorted(value.items()))


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _trace_digest(value: Any) -> str:
    if isinstance(value, np.ndarray):
        array = np.ascontiguousarray(value)
        return digest(
            {
                "dtype": array.dtype.str,
                "shape": array.shape,
                "sha256": hashlib.sha256(array.tobytes()).hexdigest(),
            },
        )
    if isinstance(value, Mapping):
        return digest({str(key): _trace_digest(item) for key, item in value.items()})
    if isinstance(value, Sequence) and not isinstance(value, str | bytes):
        return digest([_trace_digest(item) for item in value])
    return digest(value)


def run_objective_search(
    objective: TuningObjective,
    candidates: Sequence[Mapping[str, Any]],
    evaluate: Callable[[Mapping[str, Any], int, TuningObjective], float],
    *,
    tuning_seeds: Sequence[int],
    evaluation_seeds: Sequence[int],
    capture_signals: bool,
) -> ObjectiveArtifact:
    """Evaluate candidates only on tuning seeds and select deterministically."""
    tuning = tuple(tuning_seeds)
    evaluation = tuple(evaluation_seeds)
    all_seeds = tuning + evaluation
    if (
        not tuning
        or not evaluation
        or any(type(seed) is not int or seed < 0 for seed in all_seeds)
        or len(all_seeds) != len(set(all_seeds))
    ):
        raise ValueError(
            "Tuning and evaluation seeds must be valid, nonempty, and disjoint",
        )
    if not candidates or len(candidates) > objective.budget:
        raise ValueError("Candidate count must be between one and the objective budget")
    params_list = [_params(candidate) for candidate in candidates]
    if len(set(_canonical(params) for params in params_list)) != len(params_list):
        raise ValueError("Duplicate candidate parameter set")
    search_id = digest({"objective": asdict(objective), "candidates": params_list})
    results: list[CandidateResult] = []
    for params in params_list:
        values: list[tuple[int, float | None]] = []
        failed: tuple[str, str] | None = None
        for seed in tuning:
            try:
                value = float(evaluate(dict(params), seed, objective))
                if not math.isfinite(value):
                    raise ValueError("Objective returned a nonfinite score")
                values.append((seed, value))
            except Exception as exc:
                failed = (type(exc).__name__, str(exc)[:240])
                values.append((seed, None))
                break
        complete = failed is None and len(values) == len(tuning)
        score = (
            math.fsum(value for _, value in values if value is not None) / len(tuning)
            if complete
            else None
        )
        results.append(
            CandidateResult(
                params,
                tuple(values),
                score,
                "ok" if complete else "failed",
                failed[0] if failed else None,
                failed[1] if failed else None,
            ),
        )
    successful = [result for result in results if result.score is not None]
    if not successful:
        raise ValueError(
            "All candidate evaluations failed; no selection artifact created",
        )

    def selection_key(result: CandidateResult) -> tuple[float, str]:
        assert result.score is not None
        directed_score = (
            result.score if objective.direction == "minimize" else -result.score
        )
        return directed_score, _canonical(result.parameters)

    chosen = min(successful, key=selection_key)
    assert chosen.score is not None
    weights_sha = digest(
        {"kind": "parameter-selection", "parameters": chosen.parameters},
    )
    return ObjectiveArtifact(
        objective,
        search_id,
        tuning,
        evaluation,
        tuple(results),
        chosen.parameters,
        float(chosen.score),
        weights_sha,
        bool(capture_signals),
    )


def resolve_selection(
    policy: Policy,
    *,
    defaults: Mapping[str, Any],
    fixed: Mapping[str, Any] | None = None,
    artifact: ObjectiveArtifact | None = None,
    oracle: Mapping[str, Any] | None = None,
) -> TuningSelection:
    """Resolve parameters without silently substituting defaults for missing artifacts."""
    if policy == "default":
        selected = _params(defaults)
        objective = None
        artifact_id = None
        weights_id = digest({"kind": "default-parameters", "parameters": selected})
        eligible = True
    elif policy == "fixed":
        if fixed is None:
            raise ValueError("fixed policy requires explicit parameters")
        selected = _params(fixed)
        objective = None
        artifact_id = None
        weights_id = digest({"kind": "fixed-parameters", "parameters": selected})
        eligible = True
    elif policy == "artifact_tuned":
        if artifact is None:
            raise FileNotFoundError(
                "artifact_tuned policy requires its objective artifact",
            )
        selected = artifact.selected_parameters
        objective = artifact.objective.name
        artifact_id = digest(asdict(artifact))
        weights_id = artifact.weights_sha256
        eligible = True
    elif policy == "oracle":
        if oracle is None:
            raise ValueError("oracle policy requires explicit oracle parameters")
        selected = _params(oracle)
        objective = "oracle"
        artifact_id = None
        weights_id = digest({"kind": "oracle-parameters", "parameters": selected})
        eligible = False
    else:
        raise ValueError(f"Unsupported parameter policy: {policy}")
    return TuningSelection(
        policy,
        selected,
        weights_id,
        objective,
        eligible,
        artifact_id,
    )


def select_trace(
    *,
    captured_trace: Any | None,
    capture_signals: bool,
    reconstruct: Callable[[], Any] | None = None,
    reconstruction_id: str | None = None,
) -> TraceSelection:
    """Reconstruction receives a new required identity; it never impersonates capture."""
    if captured_trace is not None:
        return TraceSelection(
            captured_trace,
            _trace_digest(captured_trace),
            "captured",
            None,
            capture_signals,
        )
    if reconstruction_id is None or not reconstruction_id.strip():
        raise ValueError("Missing trace requires a new reconstruction identity")
    if reconstruct is None:
        raise FileNotFoundError(
            "No captured trace or reconstruction source is available",
        )
    reconstructed = reconstruct()
    return TraceSelection(
        reconstructed,
        _trace_digest({"reconstruction_id": reconstruction_id, "trace": reconstructed}),
        "reconstructed",
        reconstruction_id,
        capture_signals,
    )


def require_confirmatory_selection(selection: TuningSelection) -> None:
    """Prevent oracle parameters from entering confirmatory comparisons."""
    if not selection.confirmatory_eligible or selection.policy == "oracle":
        raise ValueError(
            "Oracle selections are diagnostic and cannot enter confirmation",
        )
