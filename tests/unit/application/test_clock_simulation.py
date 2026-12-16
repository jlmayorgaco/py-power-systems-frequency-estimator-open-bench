from dataclasses import asdict

import pytest

from openfreqbench.application.clock_simulation import (
    ClockSimulationConfig,
    compute_backlog_metrics,
    queue_length_histogram,
    simulate_dual_clock,
)
from openfreqbench.application.compute_model import ComputeModelConfig
from openfreqbench.core.pmu_frames import PMU_Input


def _frames(count: int) -> list[PMU_Input]:
    return [
        PMU_Input(timestamp=i / 1_000_000_000, samples=(float(i),))
        for i in range(count)
    ]


def test_frames_are_immutable_and_json_ready() -> None:
    frame = PMU_Input(1, [2, 3], 1.1)  # type: ignore[arg-type]
    assert asdict(frame) == {"timestamp": 1.0, "samples": (2.0, 3.0), "t_delivery": 1.1}
    with pytest.raises((AttributeError, TypeError)):
        frame.timestamp = 4  # type: ignore[misc]


def test_dual_clock_queues_when_processing_clock_is_behind() -> None:
    seen: list[int] = []
    result = simulate_dual_clock(
        _frames(4),
        lambda frame: seen.append(int(frame.samples[0])),
        [2, 2, 2, 2],
        config=ClockSimulationConfig(sample_period_ns=1),
    )
    assert seen == [0, 1]
    assert [row.status for row in result.rows] == [
        "processed",
        "processed",
        "queued",
        "queued",
    ]
    assert result.rows[-1].queue_len == 2


def test_queue_overflow_drops_new_frame_with_warning() -> None:
    with pytest.warns(RuntimeWarning, match="Dropped PMU frame"):
        result = simulate_dual_clock(
            _frames(3),
            lambda frame: None,
            10,
            config=ClockSimulationConfig(sample_period_ns=1, max_queue=1),
        )
    assert result.rows[2].status == "dropped"


def test_compute_model_is_gated_and_warmup_only_affects_reporting() -> None:
    frames = _frames(3)
    plain = simulate_dual_clock(
        frames,
        lambda frame: None,
        0,
        config=ClockSimulationConfig(sample_period_ns=1),
    )
    modeled = simulate_dual_clock(
        frames,
        lambda frame: None,
        0,
        config=ClockSimulationConfig(
            sample_period_ns=1,
            warmup_frames=1,
            compute_model_enabled=True,
            compute_model=ComputeModelConfig(deadtime_ns=1),
        ),
    )
    assert plain.rows[0].effective_tte_ns == 0
    assert modeled.rows[0].effective_tte_ns == 1
    assert len(modeled.reported_rows) == 2
    assert modeled.metadata["warmup_frames_excluded"] == 1


def test_backlog_metrics_handle_nan_and_queue_histogram_is_stable() -> None:
    metrics = compute_backlog_metrics([0, 10, float("nan")], [2, 20, 30], 10, 10)
    assert metrics.valid.tolist() == [True, True, False]
    assert metrics.queue_len.tolist() == [1, 1, -1]
    assert metrics.deadline_miss.tolist() == [False, False, False]
    assert queue_length_histogram([0, 1, 1, -1]) == {
        "bins": [0, 1, 2],
        "counts": [1, 2],
        "total": 3,
        "excluded": 1,
    }


def test_free_slot_at_arrival_and_processing_boundaries(caplog, tmp_path):
    import json
    import logging

    from openfreqbench.profiling.run_manifest import write_run_json

    frames = _frames(3)
    with caplog.at_level(logging.INFO):
        result = simulate_dual_clock(
            frames,
            lambda frame: None,
            [2, 1, 1],
            config=ClockSimulationConfig(
                sample_period_ns=1,
                max_queue=1,
                warmup_frames=1,
                compute_model_enabled=True,
                compute_model=ComputeModelConfig(),
            ),
        )
    assert [r.status for r in result.rows] == ["processed", "processed", "queued"]
    assert result.compute_model_summary["processed"] == 1
    assert result.compute_model_summary["measured_tte_mean_ns"] == 1
    assert "Compute model" in caplog.text and "effective_tte_p95_ns" in caplog.text
    assert "compute_model" in result.metadata
    write_run_json(tmp_path / "run.json", {}, clock=result)
    payload = json.loads((tmp_path / "run.json").read_text())["compute_model"]
    assert (
        payload["compute_model_enabled"]
        and payload["compute_model_summary"]["measured_tte_p95_ns"] == 1
    )


def test_processing_never_precedes_reference_instant():
    result = simulate_dual_clock(
        [PMU_Input(0.1, (1,), 0.05)],
        lambda frame: None,
        1,
        config=ClockSimulationConfig(sample_period_ns=10),
    )
    assert result.rows[0].t_proc_start_ns == 100_000_000
