"""Re-evaluate saved predictions under alternate non-normative rules."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import asdict, dataclass
import math
from typing import Literal, Protocol

import numpy as np

from openfreqbench.application.identity import digest
from openfreqbench.application.paired import PairedTrial, Prediction
from openfreqbench.io.trace_store import DirectoryTraceStore

OutcomeClass = Literal["stable_pass", "stable_fail", "reclassified", "not_evaluable"]


class TraceStorePort(Protocol):
    def metadata(self) -> dict[str, object]: ...

    def read(self) -> Iterator[PairedTrial]: ...

    def verify(self) -> int: ...


@dataclass(frozen=True)
class ProtocolRules:
    protocol_id: str
    threshold_hz: float
    window_start_s: float
    window_stop_s: float
    inclusive: bool = True
    units: str = "Hz"
    expected_fs_hz: float | None = None
    latency_samples: int = 0
    rule_version: str = "threshold-window-v1"

    def __post_init__(self) -> None:
        if not self.protocol_id.strip() or not self.rule_version.strip():
            raise ValueError("Protocol and rule version IDs are required")
        if self.units != "Hz":
            raise ValueError("Frequency error threshold must use Hz")
        if (
            not math.isfinite(self.threshold_hz)
            or self.threshold_hz < 0
            or not math.isfinite(self.window_start_s)
            or not math.isfinite(self.window_stop_s)
            or self.window_start_s < 0
            or self.window_stop_s <= self.window_start_s
        ):
            raise ValueError("Invalid threshold or time window")
        if self.expected_fs_hz is not None and (
            not math.isfinite(self.expected_fs_hz) or self.expected_fs_hz <= 0
        ):
            raise ValueError("expected_fs_hz must be positive and finite")
        if type(self.latency_samples) is not int or self.latency_samples < 0:
            raise ValueError("latency_samples must be nonnegative")

    @property
    def fingerprint(self) -> str:
        return digest(asdict(self))


@dataclass(frozen=True)
class TrialProtocolOutcome:
    trial_id: str
    seed: int
    scenario_id: str
    method_id: str
    signal_sha256: str
    original_pass: bool | None
    candidate_pass: bool | None
    classification: OutcomeClass
    original_max_abs_error_hz: float | None
    candidate_max_abs_error_hz: float | None
    original_valid: int
    candidate_valid: int
    expected: int
    causes: tuple[str, ...]


@dataclass(frozen=True)
class ProtocolComparison:
    original_protocol_id: str
    candidate_protocol_id: str
    original_fingerprint: str
    candidate_fingerprint: str
    study_plan_sha256: str
    study_code_sha256: str
    outcomes: tuple[TrialProtocolOutcome, ...]
    stable_pass: int
    stable_fail: int
    reclassified: int
    not_evaluable: int
    changed_trial_ids: tuple[str, ...]
    rerun_required: bool


@dataclass(frozen=True)
class _Decision:
    passed: bool | None
    max_error: float | None
    valid: int
    expected: int
    reasons: tuple[str, ...]


def _evaluate(
    trial: PairedTrial,
    prediction: Prediction,
    rules: ProtocolRules,
) -> _Decision:
    case = trial.case
    if rules.expected_fs_hz is not None and not math.isclose(
        case.fs_hz,
        rules.expected_fs_hz,
        rel_tol=0,
        abs_tol=1e-9,
    ):
        return _Decision(None, None, 0, 0, ("incompatible_grid",))
    if case.reference_hz is None:
        return _Decision(None, None, 0, 0, ("no_reference",))
    event_time = case.event_s or 0.0
    start_time = event_time + rules.window_start_s
    stop_time = event_time + rules.window_stop_s
    start = int(np.searchsorted(case.t_s, start_time, side="left"))
    stop = int(np.searchsorted(case.t_s, stop_time, side="left"))
    expected = stop - start
    if expected <= 0:
        return _Decision(None, None, 0, max(expected, 0), ("empty_window",))
    if start < rules.latency_samples:
        return _Decision(None, None, 0, expected, ("latency_overlap",))
    estimate = prediction.frequency_hz[start:stop]
    reference = case.reference_hz[start:stop]
    mask = prediction.valid[start:stop] & np.isfinite(estimate) & np.isfinite(reference)
    count = int(np.count_nonzero(mask))
    if count != expected:
        reasons = ["insufficient_coverage"]
        if not np.isfinite(reference).all():
            reasons.append("invalid_reference")
        return _Decision(None, None, count, expected, tuple(reasons))
    max_error = float(np.max(np.abs(estimate - reference)))
    passed = (
        max_error <= rules.threshold_hz
        if rules.inclusive
        else max_error < rules.threshold_hz
    )
    return _Decision(passed, max_error, count, expected, ())


def compare_protocols(
    store: TraceStorePort | DirectoryTraceStore,
    original: ProtocolRules,
    candidate: ProtocolRules,
    *,
    method_ids: tuple[str, ...] | None = None,
) -> ProtocolComparison:
    """Verify a study once, score only stored arrays, and classify every method/trial."""
    info = store.metadata()
    store.verify()
    plan_hash = str(info["plan_sha256"])
    provenance = info.get("provenance")
    if not isinstance(provenance, dict) or "code_sha256" not in provenance:
        raise ValueError("TraceStore lacks code version provenance")
    code_hash = str(provenance["code_sha256"])
    plan = info.get("plan")
    if not isinstance(plan, dict) or not isinstance(plan.get("methods"), list):
        raise ValueError("TraceStore lacks a valid method plan")
    available_methods = {str(method.get("id")) for method in plan["methods"]}
    if method_ids is not None and not set(method_ids).issubset(available_methods):
        raise ValueError("Requested method is absent from the verified TraceStore")
    outcomes = []
    for trial in store.read():
        for prediction in trial.predictions:
            if method_ids is not None and prediction.method_id not in method_ids:
                continue
            before = _evaluate(trial, prediction, original)
            after = _evaluate(trial, prediction, candidate)
            if before.passed is None or after.passed is None:
                classification: OutcomeClass = "not_evaluable"
            elif before.passed != after.passed:
                classification = "reclassified"
            elif before.passed:
                classification = "stable_pass"
            else:
                classification = "stable_fail"
            trial_id = digest(
                {
                    "scenario": trial.case.scenario_id,
                    "seed": trial.case.seed,
                    "signal_sha256": trial.signal_sha256,
                    "method": prediction.method_id,
                    "backend": prediction.backend,
                },
            )
            outcomes.append(
                TrialProtocolOutcome(
                    trial_id,
                    trial.case.seed,
                    trial.case.scenario_id,
                    prediction.method_id,
                    trial.signal_sha256,
                    before.passed,
                    after.passed,
                    classification,
                    before.max_error,
                    after.max_error,
                    before.valid,
                    after.valid,
                    max(before.expected, after.expected),
                    tuple(dict.fromkeys((*before.reasons, *after.reasons))),
                ),
            )
    outcomes_tuple = tuple(outcomes)
    changed = tuple(
        item.trial_id
        for item in outcomes_tuple
        if item.classification == "reclassified"
    )
    counts = {
        kind: sum(item.classification == kind for item in outcomes_tuple)
        for kind in (
            "stable_pass",
            "stable_fail",
            "reclassified",
            "not_evaluable",
        )
    }
    return ProtocolComparison(
        original.protocol_id,
        candidate.protocol_id,
        original.fingerprint,
        candidate.fingerprint,
        plan_hash,
        code_hash,
        outcomes_tuple,
        counts["stable_pass"],
        counts["stable_fail"],
        counts["reclassified"],
        counts["not_evaluable"],
        changed,
        any("incompatible_grid" in item.causes for item in outcomes_tuple),
    )
