"""Collect ``output-freshness-v1`` traces without modifying an estimator.

An estimator without a declaration is consumed with unknown freshness. The
declarations below are opt-in. They read what a method already exposes, or its
native ``freshness``, never see a reference, and never change the delivered value.

A non-finite input sample never supports an ``updated`` value. The collector
reports a new value whose declared support contains one as ``substitute``, and
never uses the timestamp of such a sample as a data time.
"""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import dataclass
import math
from typing import Protocol

import numpy as np
from numpy.typing import ArrayLike, NDArray

from openfreqbench.estimators.common.freshness import Declared, Event
from openfreqbench.estimators.common.types import EstimatorOutput
from openfreqbench.estimators.monophasic.f2_window.goertzel import GoertzelEstimator
from openfreqbench.estimators.monophasic.f3_recursive.rdft import RDFTEstimator
from openfreqbench.estimators.monophasic.f3_recursive.zero_crossing import (
    ZeroCrossingEstimator,
)
from openfreqbench.metrics.freshness import (
    FreshnessTrace,
    FreshOutput,
    legacy_output,
    same_bits,
)


class StreamingMethod(Protocol):
    """The part of ``BaseEstimator`` that the collector uses."""

    def reset(self) -> None: ...

    def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput: ...


Declaration = Callable[[EstimatorOutput], Declared]


def zero_crossing_declaration(estimator: ZeroCrossingEstimator) -> Declaration:
    """Read the ``decision`` that ZeroCrossing already exposes (#253).

    The support covers the whole interval and its filter windows. The filter
    turns a NaN into a sign change, so a loss can create a crossing at either
    end, and the estimator accepts the false interval as fresh.
    """
    if not isinstance(estimator, ZeroCrossingEstimator):
        raise TypeError("Expected a ZeroCrossingEstimator")
    events: dict[str, Event] = {
        "initialized": "default",
        "fresh": "new",
        "held": "same",
        "rejected": "same",
    }
    window = int(estimator._config["filter_win"])

    def classify(output: EstimatorOutput) -> Declared:
        event = events[estimator.decision]
        interval = estimator.interval_samples
        if event != "new" or interval is None:
            return Declared(event)
        return Declared(event, support_samples=math.ceil(interval) + window + 1)

    return classify


def valid_marks_new(
    default_hz: float,
    *,
    default_is_sentinel: bool = False,
) -> Declaration:
    """Declare a method that sets ``valid`` only on new values and holds between.

    With ``default_is_sentinel`` a new value equal to the default is a
    substitute, because the method returns the default when it has no estimate.
    A true estimate with those exact bits would be misreported.
    """
    seen = False

    def classify(output: EstimatorOutput) -> Declared:
        nonlocal seen
        if output.valid:
            seen = True
            missing = default_is_sentinel and output.frequency_hz == default_hz
            return Declared("default" if missing else "new")
        if seen:
            return Declared("same")
        at_default = output.frequency_hz == default_hz
        return Declared("default" if at_default else "withdrawn")

    return classify


def goertzel_declaration(nominal_hz: float = 60.0) -> Declaration:
    """Declare Goertzel: one estimate per block, ``nominal_hz`` when it has none."""
    return valid_marks_new(nominal_hz, default_is_sentinel=True)


def rdft_declaration(estimator: RDFTEstimator) -> Declaration:
    """Declare RDFT, whose mask marks new values only under ``in-band-v1``."""
    if not isinstance(estimator, RDFTEstimator):
        raise TypeError("Expected an RDFTEstimator")
    if estimator._config.get("validity_policy") != "in-band-v1":
        raise ValueError("RDFT freshness needs validity_policy in-band-v1")
    return valid_marks_new(estimator.NOMINAL_FREQ_HZ)


def native_declaration(estimator: object) -> Declaration:
    """Read the ``freshness`` that IpDFT, FFTPeak and WLS declare (#343)."""
    if not isinstance(getattr(estimator, "freshness", None), Declared):
        raise TypeError("Expected an estimator with a native freshness")

    def classify(output: EstimatorOutput) -> Declared:
        declared: Declared = estimator.freshness  # type: ignore[attr-defined]
        return declared

    return classify


def find_declaration(
    estimator: object,
) -> tuple[str, Callable[[], Declaration] | None]:
    """Return ``native``, ``adapter`` or ``none`` with the declaration, if any.

    RDFT without ``in-band-v1`` has none, because its mask does not mark new
    values.
    """
    if isinstance(getattr(estimator, "freshness", None), Declared):
        return "native", lambda: native_declaration(estimator)
    if isinstance(estimator, ZeroCrossingEstimator):
        return "adapter", lambda: zero_crossing_declaration(estimator)
    if isinstance(estimator, GoertzelEstimator):
        return "adapter", lambda: goertzel_declaration(estimator.NOMINAL_FREQ_HZ)
    if (
        isinstance(estimator, RDFTEstimator)
        and estimator._config.get("validity_policy") == "in-band-v1"
    ):
        return "adapter", lambda: rdft_declaration(estimator)
    return "none", None


def newest_observed(
    times_s: ArrayLike,
    observed: ArrayLike,
) -> NDArray[np.float64]:
    """Return the timestamp of the newest observed sample, NaN before the first."""
    times = np.asarray(times_s, dtype=np.float64)
    mask = np.asarray(observed)
    if mask.dtype.kind != "b" or mask.shape != times.shape or times.ndim != 1:
        raise ValueError("Expected one boolean per timestamp")
    last = np.maximum.accumulate(np.where(mask, np.arange(times.size), -1))
    return np.asarray(np.where(last >= 0, times[last], np.nan), dtype=np.float64)


@dataclass(frozen=True, eq=False)
class Collected:
    """A validated trace next to the historical mask of the same run."""

    trace: FreshnessTrace
    historical_valid: NDArray[np.bool_]


def collect_stream(
    method: StreamingMethod,
    voltage: ArrayLike,
    times_s: ArrayLike,
    declare: Callable[[], Declaration] | None = None,
    *,
    source_s: ArrayLike | None = None,
    resets: Collection[int] = (),
) -> Collected:
    """Run ``update`` once per sample and attach states and clocks.

    Parameters
    ----------
    method
        A streaming estimator in its initial state.
    voltage, times_s
        One sample and one timestamp in seconds per instant. The timestamp is
        also the emission time. No processing time is added.
    declare
        Builds a declaration for each segment. None keeps freshness unknown.
    source_s
        Timestamp of the newest observed sample at each instant, NaN if none.
        Needed when samples are missing or repaired. Default: ``times_s``.
        A non-finite sample is never the newest observed one.
    resets
        Sample indices before which ``method.reset()`` is called.
    """
    v = np.asarray(voltage, dtype=np.float64)
    times = np.asarray(times_s, dtype=np.float64)
    source = times if source_s is None else np.asarray(source_s, dtype=np.float64)
    if v.ndim != 1 or not v.size or times.shape != v.shape or source.shape != v.shape:
        raise ValueError("Expected equal nonempty one-dimensional vectors")
    usable = np.isfinite(v)
    lost = ~usable & ~(source > times)  # leave a future clock to the validator
    source = np.where(lost, np.minimum(source, newest_observed(times, usable)), source)
    if any(not 0 <= index < v.size for index in resets):
        raise ValueError("Reset outside the record")
    classify = declare() if declare else None
    outputs: list[FreshOutput] = []
    valid = np.empty(v.size, dtype=np.bool_)
    last: FreshOutput | None = None
    newest = -math.inf  # data time of the last update, kept across resets
    for i, (sample, time) in enumerate(zip(v.tolist(), times.tolist(), strict=True)):
        reset = i in resets
        if reset:
            method.reset()
            classify = declare() if declare else None
            last = None
        output = method.update(sample, time)
        hz = float(output.frequency_hz)
        valid[i] = bool(output.valid) and math.isfinite(hz)
        if classify is None:
            outputs.append(
                legacy_output(hz, time, valid=bool(output.valid), reset=reset),
            )
            continue
        declared = classify(output)
        fresh = FreshOutput(math.nan if math.isnan(hz) else hz, "invalid", time)
        if math.isfinite(hz):
            if declared.event == "new":
                if declared.lag_samples < 0 or declared.support_samples < 1:
                    raise ValueError("Expected lag >= 0 and support >= 1 samples")
                index = i - declared.lag_samples
                data = float(source[index]) if index >= 0 else math.nan
                first = max(index + 1 - declared.support_samples, 0)
                clean = index >= 0 and bool(usable[first : index + 1].all())
                if clean and data > newest:
                    fresh = FreshOutput(hz, "updated", time, data)
                    newest = data
                else:
                    known = None if math.isnan(data) else data
                    fresh = FreshOutput(hz, "substitute", time, known)
                last = fresh
            elif declared.event == "default":
                fresh = last = FreshOutput(hz, "substitute", time)
            elif (
                declared.event == "same"
                and last is not None
                and same_bits(hz, last.frequency_hz)
            ):
                state = "retained" if last.state == "updated" else last.state
                fresh = FreshOutput(hz, state, time, last.physical_s)
        outputs.append(
            FreshOutput(
                fresh.frequency_hz,
                fresh.state,
                time,
                fresh.physical_s,
                reset,
            ),
        )
    return Collected(FreshnessTrace.from_outputs(outputs), valid)


def first_response(
    build: Callable[[], StreamingMethod],
    voltage: ArrayLike,
    times_s: ArrayLike,
    index: int,
    step: float = 0.1,
) -> int | None:
    """Return the outputs until a step added from ``index`` on is first visible.

    It audits a declared data time without a reference: a method cannot depend
    on sample ``index`` in an output that the step leaves unchanged. None means
    that no output changed. A hold lengthens the result, so take the minimum
    over several positions. A saturated or held output can hide a dependence.
    """
    v = np.array(voltage, dtype=np.float64)
    if not 0 <= index < v.size:
        raise ValueError("Expected an index inside the record")
    changed = v.copy()
    changed[index:] += step
    before = collect_stream(build(), v, times_s).trace.frequency_hz
    after = collect_stream(build(), changed, times_s).trace.frequency_hz
    different = np.flatnonzero(
        before.view(np.int64) != after.view(np.int64),
    )
    return int(different[0]) - index if different.size else None
