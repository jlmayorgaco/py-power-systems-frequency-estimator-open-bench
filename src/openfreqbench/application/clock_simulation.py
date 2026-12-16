"""Deterministic local dual-clock simulation for PMU frames and CPU queues."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass, replace
import logging
from typing import Any, Literal
import warnings

import numpy as np
from numpy.typing import NDArray

from openfreqbench.application.compute_model import ComputeModel, ComputeModelConfig
from openfreqbench.core.pmu_frames import PMU_Input

FrameStatus = Literal["processed", "queued", "dropped"]


@dataclass(frozen=True)
class ClockSimulationConfig:
    sample_period_ns: int
    max_queue: int | None = None
    initial_t_proc_ns: int = 0
    compute_model_enabled: bool = False
    compute_model: ComputeModelConfig | None = None
    warmup_frames: int = 0
    real_sleep: bool = False

    def __post_init__(self) -> None:
        for name, value in (
            ("sample_period_ns", self.sample_period_ns),
            ("initial_t_proc_ns", self.initial_t_proc_ns),
            ("warmup_frames", self.warmup_frames),
        ):
            if (
                type(value) is not int
                or value < 0
                or (name == "sample_period_ns" and value == 0)
            ):
                raise ValueError(f"{name} must be a valid nonnegative integer")
        if self.max_queue is not None and (
            type(self.max_queue) is not int or self.max_queue < 1
        ):
            raise ValueError("max_queue must be a positive integer")
        if type(self.compute_model_enabled) is not bool:
            raise ValueError("compute_model_enabled must be boolean")
        if self.compute_model_enabled and self.compute_model is None:
            raise ValueError(
                "compute_model_enabled requires a compute_model configuration",
            )


@dataclass(frozen=True)
class ClockFrameResult:
    frame_index: int
    t_sim_ns: int
    t_delivery_ns: int | None
    t_proc_start_ns: int | None
    t_proc_end_ns: int | None
    measured_tte_ns: int | None
    effective_tte_ns: int | None
    queue_len: int
    queuing_delay_ns: int | None
    deadline_miss: bool | None
    utilization: float | None
    status: FrameStatus
    output: Any = None


@dataclass(frozen=True)
class ClockSimulationResult:
    rows: tuple[ClockFrameResult, ...]
    sample_period_ns: int
    warmup_frames: int
    compute_model_enabled: bool
    compute_model_config: dict[str, object] | None
    compute_model_summary: dict[str, object]

    @property
    def reported_rows(self) -> tuple[ClockFrameResult, ...]:
        return tuple(row for row in self.rows if row.frame_index >= self.warmup_frames)

    @property
    def metadata(self) -> dict[str, object]:
        return {
            "warmup_frames_excluded": min(len(self.rows), self.warmup_frames),
            "warmup_exclusion_note": "Warm-up rows remain in clock control and are omitted only from reported_rows.",
            "sample_period_ns": self.sample_period_ns,
            "compute_model_enabled": self.compute_model_enabled,
            "compute_model": self.compute_model_config,
            "compute_model_summary": self.compute_model_summary,
        }


@dataclass(frozen=True)
class BacklogMetrics:
    deadline_miss: NDArray[np.bool_]
    queue_len: NDArray[np.int64]
    queuing_delay_ns: NDArray[np.float64]
    utilization: NDArray[np.float64]
    valid: NDArray[np.bool_]


def simulate_dual_clock(
    frames: Iterable[PMU_Input],
    update: Callable[[PMU_Input], Any],
    measured_tte_ns: int | Sequence[int] | Callable[[PMU_Input, int], int] = 0,
    *,
    config: ClockSimulationConfig,
) -> ClockSimulationResult:
    """Advance reference/simulation time independently from processing time.

    A frame is updated only when ``T_proc <= T_sim`` and its optional delivery
    timestamp has arrived. Overload leaves frames queued; a full queue drops the
    newest frame with a warning. No real sleeps occur unless explicitly enabled
    in a non-fast ComputeModelConfig and requested via ``real_sleep``.
    """
    frame_list = tuple(frames)
    if not all(isinstance(frame, PMU_Input) for frame in frame_list):
        raise TypeError("frames must contain PMU_Input values")
    if not callable(update):
        raise TypeError("update must be callable")
    if config.compute_model_enabled:
        assert config.compute_model is not None
        model = ComputeModel(config.compute_model)
    else:
        model = None

    # Only the deterministic duration may repeat. Always run the estimator,
    # measure each frame and advance the queue, even when two costs match.
    reuse_duration = (
        model is not None
        and model.config.jitter_distribution == "none"
        and not config.real_sleep
    )
    last_measured: int | None = None
    last_effective = 0
    rows: list[ClockFrameResult] = []
    queued: deque[int] = deque()
    t_proc_ns = config.initial_t_proc_ns
    tte_before: list[int] = []
    tte_after: list[int] = []
    previous_t_sim: int | None = None

    def measured_for(frame: PMU_Input, index: int) -> int:
        value: Any
        if callable(measured_tte_ns):
            value = measured_tte_ns(frame, index)
        elif isinstance(measured_tte_ns, Sequence) and not isinstance(
            measured_tte_ns,
            str | bytes,
        ):
            if index >= len(measured_tte_ns):
                raise ValueError(
                    "measured_tte_ns sequence must cover every input frame",
                )
            value = measured_tte_ns[index]
        else:
            value = measured_tte_ns
        if type(value) is not int or value < 0:
            raise ValueError(
                "measured TTE must be a nonnegative integer nanosecond value",
            )
        return value

    def advance(t_sim_ns: int) -> None:
        nonlocal t_proc_ns, last_measured, last_effective
        while queued and t_proc_ns <= t_sim_ns:
            frame_index = queued[0]
            queued_frame = frame_list[frame_index]
            available_ns = (
                rows[frame_index].t_delivery_ns
                if rows[frame_index].t_delivery_ns is not None
                else rows[frame_index].t_sim_ns
            )
            if available_ns is not None and available_ns > t_sim_ns:
                break
            queued.popleft()
            start_ns = max(t_proc_ns, rows[frame_index].t_sim_ns, available_ns or 0)
            tte = measured_for(queued_frame, frame_index)
            if frame_index >= config.warmup_frames:
                tte_before.append(tte)
            output = update(queued_frame)
            if model is None:
                effective = tte
            elif reuse_duration and tte == last_measured:
                effective = last_effective
            else:
                effective = model.apply(
                    tte,
                    real_sleep=config.real_sleep,
                ).effective_tte_ns
                if reuse_duration:
                    last_measured = tte
                    last_effective = effective
            if frame_index >= config.warmup_frames:
                tte_after.append(effective)
            end_ns = start_ns + effective
            t_proc_ns = end_ns
            prior = rows[frame_index]
            rows[frame_index] = ClockFrameResult(
                frame_index,
                prior.t_sim_ns,
                prior.t_delivery_ns,
                start_ns,
                end_ns,
                tte,
                effective,
                len(queued),
                max(0, start_ns - prior.t_sim_ns),
                end_ns > prior.t_sim_ns + config.sample_period_ns,
                min(1.0, effective / config.sample_period_ns),
                "processed",
                output,
            )
            if effective > 0 and t_proc_ns > t_sim_ns:
                break

    for index, frame in enumerate(frame_list):
        t_sim_ns = round(frame.timestamp * 1_000_000_000)
        if previous_t_sim is not None and t_sim_ns <= previous_t_sim:
            raise ValueError("frame reference timestamps must strictly increase")
        previous_t_sim = t_sim_ns
        delivery_ns = (
            None
            if frame.t_delivery is None
            else round(frame.t_delivery * 1_000_000_000)
        )
        advance(t_sim_ns)
        rows.append(
            ClockFrameResult(
                index,
                t_sim_ns,
                delivery_ns,
                None,
                None,
                None,
                None,
                len(queued),
                None,
                None,
                None,
                "queued",
            ),
        )
        if config.max_queue is not None and len(queued) >= config.max_queue:
            rows[index] = ClockFrameResult(
                index,
                t_sim_ns,
                delivery_ns,
                None,
                None,
                None,
                None,
                len(queued),
                None,
                None,
                None,
                "dropped",
            )
            warnings.warn(
                f"Dropped PMU frame {index}: queue capacity {config.max_queue} reached",
                RuntimeWarning,
                stacklevel=2,
            )
        else:
            queued.append(index)

        advance(t_sim_ns)
    for pending in queued:
        rows[pending] = replace(rows[pending], queue_len=len(queued))

    summary: dict[str, object] = {
        "processed": len(tte_before),
        "measured_tte_mean_ns": float(np.mean(tte_before)) if tte_before else None,
        "measured_tte_p95_ns": (
            float(np.percentile(tte_before, 95)) if tte_before else None
        ),
        "effective_tte_mean_ns": float(np.mean(tte_after)) if tte_after else None,
        "effective_tte_p95_ns": (
            float(np.percentile(tte_after, 95)) if tte_after else None
        ),
        "effective_minus_measured_mean_ns": (
            float(np.mean(np.asarray(tte_after) - np.asarray(tte_before)))
            if tte_before
            else None
        ),
    }
    if model is not None:
        logging.getLogger(__name__).info(
            "Compute model %s, TTE summary %s",
            model.to_dict(),
            summary,
        )
    return ClockSimulationResult(
        tuple(rows),
        config.sample_period_ns,
        config.warmup_frames,
        config.compute_model_enabled,
        asdict(config.compute_model) if config.compute_model else None,
        summary,
    )


def compute_backlog_metrics(
    t_sim_ns: Sequence[float] | NDArray[np.float64],
    t_proc_ns: Sequence[float] | NDArray[np.float64],
    frame_period_ns: int,
    deadlines_ns: int | Sequence[float] | NDArray[np.float64],
) -> BacklogMetrics:
    """Vectorized backlog, deadline, delay, and clipped utilization metrics.

    NaN entries are marked invalid, with queue length -1 and NaN time metrics;
    consumers must consult the returned validity mask.
    """
    sim = np.asarray(t_sim_ns, dtype=np.float64)
    proc = np.asarray(t_proc_ns, dtype=np.float64)
    if (
        sim.ndim != 1
        or proc.shape != sim.shape
        or type(frame_period_ns) is not int
        or frame_period_ns <= 0
    ):
        raise ValueError(
            "Clock arrays must be matching 1D vectors and frame_period_ns positive",
        )
    deadlines = np.asarray(deadlines_ns, dtype=np.float64)
    if deadlines.ndim == 0:
        deadlines = np.full(sim.shape, float(deadlines), dtype=np.float64)
    if deadlines.shape != sim.shape or np.any(deadlines[np.isfinite(deadlines)] < 0):
        raise ValueError("deadlines_ns must be nonnegative scalar or matching vector")
    valid = np.isfinite(sim) & np.isfinite(proc) & np.isfinite(deadlines)
    delay = np.full(sim.shape, np.nan, dtype=np.float64)
    delay[valid] = np.maximum(0.0, proc[valid] - sim[valid])
    queue = np.full(sim.shape, -1, dtype=np.int64)
    queue[valid] = np.ceil(delay[valid] / frame_period_ns).astype(np.int64)
    missed = np.zeros(sim.shape, dtype=bool)
    missed[valid] = proc[valid] > sim[valid] + deadlines[valid]
    delta_proc = np.zeros(sim.shape, dtype=np.float64)
    if sim.size > 1:
        pair_valid = valid[1:] & valid[:-1]
        delta_proc[1:][pair_valid] = np.maximum(0.0, np.diff(proc)[pair_valid])
    utilization = np.full(sim.shape, np.nan, dtype=np.float64)
    utilization[valid] = np.clip(delta_proc[valid] / frame_period_ns, 0.0, 1.0)
    return BacklogMetrics(missed, queue, delay, utilization, valid)


def queue_length_histogram(
    queue_len: Sequence[int] | NDArray[np.int64],
) -> dict[str, list[int] | int]:
    """Return stable integer-centered queue bins; -1 is an unknown sentinel."""
    values = np.asarray(queue_len)
    if values.ndim != 1 or values.dtype.kind not in "iu":
        raise ValueError("queue_len must be a one-dimensional integer vector")
    if np.any(values < -1):
        raise ValueError("queue_len values must be nonnegative or -1 for unknown")
    valid = values[values >= 0]
    max_queue = int(valid.max()) if valid.size else -1
    edges = list(range(max_queue + 2))
    counts = [int(np.count_nonzero(valid == value)) for value in range(max_queue + 1)]
    return {
        "bins": edges,
        "counts": counts,
        "total": int(valid.size),
        "excluded": int(values.size - valid.size),
    }
