"""Paired, single-channel event experiments. All times are in seconds."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractContextManager
from copy import copy
from dataclasses import dataclass
import hashlib
import math
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from openfreqbench.application.protocol import EvaluationProtocol, score_resolved
from openfreqbench.metrics.event_windows import WindowScore, WindowSpan

MeasureBlock = Callable[[str, int], AbstractContextManager[None]]


class Reading(Protocol):
    """Only the method's reported value and validity cross the input boundary."""

    @property
    def frequency_hz(self) -> float: ...

    @property
    def valid(self) -> bool: ...


class OnlineEstimator(Protocol):
    def reset(self) -> None: ...

    def update(self, voltage: float, timestamp: float) -> Reading: ...


@dataclass(frozen=True)
class Method:
    """Factory arguments are sampling rate and nominal frequency, both in Hz."""

    name: str
    create: Callable[[float, float], OnlineEstimator]


@dataclass(frozen=True)
class BlockMethod:
    """Estimate one complete regular record, reset state per call, no reference access."""

    name: str
    backend: str
    compute: Callable[
        [NDArray[np.float64], float, float],
        tuple[NDArray[np.float64], NDArray[np.bool_]],
    ]


@dataclass(frozen=True, eq=False)
class EventCase:
    """Uniform, single-channel input and scoring reference on the same grid."""

    scenario_id: str
    seed: int
    fs_hz: float
    nominal_hz: float
    event_s: float | None
    t_s: NDArray[np.float64]
    v_pu: NDArray[np.float64]
    reference_hz: NDArray[np.float64] | None

    def __post_init__(self) -> None:
        if not self.scenario_id.strip():
            raise ValueError("Missing scenario id")
        if not all(math.isfinite(x) and x > 0 for x in (self.fs_hz, self.nominal_hz)):
            raise ValueError("Expected positive finite rates")
        for field in ("t_s", "v_pu", "reference_hz"):
            raw = getattr(self, field)
            if field == "reference_hz" and raw is None:
                continue
            array = np.array(raw, dtype="<f8", copy=True)
            if (
                array.ndim != 1
                or not array.size
                or (field != "t_s" and array.shape != self.t_s.shape)
            ):
                raise ValueError(f"{field} must be a nonempty matching 1D array")
            if field != "reference_hz" and not np.all(np.isfinite(array)):
                raise ValueError(f"{field} contains nonfinite samples")
            array.setflags(write=False)
            object.__setattr__(self, field, array)
        if not np.allclose(
            self.t_s,
            np.arange(self.t_s.size) / self.fs_hz,
            rtol=0,
            atol=1e-12,
        ):
            raise ValueError("Expected a regular time grid starting at zero")
        if (
            self.event_s is not None
            and not 0 <= self.event_s < self.t_s.size / self.fs_hz
        ):
            raise ValueError("Event outside the recording")

    def with_voltage(self, seed: int, voltage: NDArray[np.float64]) -> EventCase:
        """Share the validated time grid and reference when only voltage varies."""
        values = np.array(voltage, dtype="<f8", order="C", copy=True)
        if values.shape != self.t_s.shape or not np.isfinite(values).all():
            raise ValueError("Expected finite voltage on the same time grid")
        values.setflags(write=False)
        case = copy(self)
        object.__setattr__(case, "seed", seed)
        object.__setattr__(case, "v_pu", values)
        return case

    def signal_sha256(self) -> str:
        """Hash time then voltage, each a contiguous little-endian float64 vector."""
        digest = hashlib.sha256(self.t_s.tobytes())
        digest.update(self.v_pu.tobytes())
        return digest.hexdigest()


@dataclass(frozen=True, eq=False)
class Prediction:
    method_id: str
    frequency_hz: NDArray[np.float64]
    valid: NDArray[np.bool_]
    scores: tuple[WindowScore, ...]
    backend: str = "python-sample"


@dataclass(frozen=True)
class PairedTrial:
    case: EventCase
    signal_sha256: str
    predictions: tuple[Prediction, ...]
    expected: int = 0
    attempted: int = 0
    succeeded: int = 0
    failures: tuple[TrialFailure, ...] = ()

    def __post_init__(self) -> None:
        # Native batches and restored traces use the original three-argument constructor.
        if self.expected == self.attempted == self.succeeded == 0:
            size = len(self.predictions) + len(self.failures)
            object.__setattr__(self, "expected", size)
            object.__setattr__(self, "attempted", size)
            object.__setattr__(self, "succeeded", len(self.predictions))


@dataclass(frozen=True)
class TrialFailure:
    """Bounded diagnostic for one method that could not produce a score."""

    seed: int
    method_id: str
    stage: str
    kind: str
    error_type: str
    diagnostic: str


class _UpdateFailure(Exception):
    def __init__(self, error: Exception, index: int):
        self.error = error
        self.index = index


class _GapFailure(Exception):
    def __init__(self, index: int):
        self.index = index


class _TruncatedFailure(Exception):
    pass


def _failure(
    seed: int,
    method: Method | BlockMethod,
    stage: str,
    error: Exception,
) -> TrialFailure:
    kind = (
        "no_start"
        if stage == "update:0"
        else "truncated" if stage == "output" else "exception"
    )
    return TrialFailure(
        seed,
        method.name,
        stage,
        kind,
        type(error).__name__,
        str(error)[:240],
    )


def _samplewise_with_estimator(
    case: EventCase,
    estimator: OnlineEstimator,
) -> tuple[NDArray[np.float64], NDArray[np.bool_]]:
    y = np.empty_like(case.t_s)
    valid = np.empty(y.shape, dtype=bool)
    for i, (t, voltage) in enumerate(zip(case.t_s, case.v_pu, strict=True)):
        try:
            value = estimator.update(float(voltage), timestamp=float(t))
        except Exception as error:
            raise _UpdateFailure(error, i) from error
        if value is None:
            raise _GapFailure(i)
        y[i] = value.frequency_hz
        valid[i] = value.valid and math.isfinite(y[i])
    return y, valid


def _evaluate(
    case: EventCase,
    method: BlockMethod,
    spans: tuple[WindowSpan, ...],
) -> Prediction:
    # Isolate other methods from an in-place kernel or a reused output buffer.
    raw, mask = method.compute(case.v_pu.copy(), case.fs_hz, case.nominal_hz)
    y = np.array(raw, dtype=np.float64, copy=True)
    valid = np.asarray(mask)
    if y.shape != case.t_s.shape or valid.shape != case.t_s.shape:
        raise _TruncatedFailure("expected one estimate and boolean per sample")
    return score_prediction(case, method.name, method.backend, y, valid, spans)


def resolve_windows(case: EventCase) -> tuple[WindowSpan, ...]:
    """Resolve once for all predictions on the same grid and event."""
    return EvaluationProtocol.event(case.nominal_hz).resolve(case)


def score_prediction(
    case: EventCase,
    name: str,
    backend: str,
    y: NDArray[np.float64],
    valid: NDArray[np.bool_],
    spans: tuple[WindowSpan, ...] | None = None,
) -> Prediction:
    """Take ownership of a prediction and apply the same scoring for every route."""
    if y.shape != case.t_s.shape or valid.shape != y.shape or valid.dtype.kind != "b":
        raise ValueError(f"{name}: expected one estimate and boolean per sample")
    valid = valid & np.isfinite(y)
    y.setflags(write=False)
    valid.setflags(write=False)
    if spans is None:
        spans = resolve_windows(case)
    scores = score_resolved(case, y, valid, spans)
    return Prediction(name, y, valid, scores, backend)


def run_paired(
    source: Callable[[int], EventCase],
    methods: Sequence[Method | BlockMethod],
    seeds: Sequence[int],
    *,
    protocol: EvaluationProtocol | None = None,
    continue_on_failure: bool = False,
    measure: MeasureBlock | None = None,
) -> Iterator[PairedTrial]:
    """Build once per seed; strict mode propagates errors, continuation keeps successes."""
    methods, seeds = tuple(methods), tuple(seeds)
    names = [m.name for m in methods]
    if (
        len(names) < 2
        or any(not name.strip() for name in names)
        or len(names) != len(set(names))
    ):
        raise ValueError("Expected at least two distinct named methods")
    if not seeds or any(type(seed) is not int or seed < 0 for seed in seeds):
        raise ValueError("Expected nonnegative integer seeds")
    if len(seeds) != len(set(seeds)):
        raise ValueError("Duplicate seed")
    for seed in seeds:
        case = source(seed)
        if case.seed != seed:
            raise ValueError("Source returned a different seed")
        spans = (protocol or EvaluationProtocol.event(case.nominal_hz)).resolve(case)
        predictions: list[Prediction] = []
        failures: list[TrialFailure] = []
        attempted = 0
        for method in methods:
            attempted += 1
            if isinstance(method, Method):
                # Construction and reset can reject configuration; keep those
                # errors outside the recoverable update boundary.
                estimator = method.create(case.fs_hz, case.nominal_hz)
                estimator.reset()
                try:
                    if measure is None:
                        y, valid = _samplewise_with_estimator(case, estimator)
                    else:
                        with measure(method.name, seed):
                            y, valid = _samplewise_with_estimator(case, estimator)
                    prediction = score_prediction(
                        case,
                        method.name,
                        "python-sample",
                        y,
                        valid,
                        spans,
                    )
                except _UpdateFailure as wrapped:
                    if not continue_on_failure:
                        raise wrapped.error from None
                    stage = f"update:{wrapped.index}"
                    failures.append(_failure(seed, method, stage, wrapped.error))
                    continue
                except _GapFailure as gap:
                    if not continue_on_failure:
                        raise ValueError(
                            f"{method.name}: missing output at sample {gap.index}",
                        ) from None
                    failures.append(
                        TrialFailure(
                            seed,
                            method.name,
                            f"update:{gap.index}",
                            "gap",
                            "MissingOutput",
                            "Estimator returned no reading",
                        ),
                    )
                    continue
            else:
                try:
                    prediction = _evaluate(case, method, spans)
                except _TruncatedFailure as error:
                    if not continue_on_failure:
                        raise ValueError(str(error)) from error
                    failures.append(_failure(seed, method, "output", error))
                    continue
                except Exception as error:
                    if not continue_on_failure:
                        raise
                    failures.append(_failure(seed, method, "compute", error))
                    continue
            predictions.append(prediction)
        yield PairedTrial(
            case,
            case.signal_sha256(),
            tuple(predictions),
            len(methods),
            attempted,
            len(predictions),
            tuple(failures),
        )
