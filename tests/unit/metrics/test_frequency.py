"""Unit tests for compute_metrics."""

from __future__ import annotations

import numpy as np
import pytest

from openfreqbench.core.config_models import MetricsCfg
from openfreqbench.metrics.frequency import MetricConfig, compute_metrics


def test_compute_metrics_perfect_estimate():
    fs = 10_000.0
    n = int(fs * 1.0)
    f_true = np.full(n, 60.0)
    f_hat = np.full(n, 60.0)
    cfg = MetricConfig(fs_hz=fs, f_nom=60.0)
    metrics = compute_metrics(
        f_hat,
        f_true,
        exec_time_s=0.001,
        latency_samples=0,
        cfg=cfg,
    )
    assert metrics["RMSE_HZ"]["value"] < 1e-10


def test_compute_metrics_returns_expected_keys():
    fs = 1_000.0
    n = 1000
    f_true = np.full(n, 60.0)
    f_hat = np.full(n, 60.1)
    cfg = MetricConfig(fs_hz=fs, f_nom=60.0)
    metrics = compute_metrics(
        f_hat,
        f_true,
        exec_time_s=0.001,
        latency_samples=0,
        cfg=cfg,
    )
    for key in [
        "RMSE_HZ",
        "MAE_HZ",
        "BIAS_HZ",
        "TIME_PER_SAMPLE_US",
        "LATENCY_SAMPLES",
    ]:
        assert key in metrics, f"Missing key: {key}"


def test_dynamic_metrics_exclude_warmup_when_there_is_no_event():
    fs = 1_000.0
    truth = np.full(1_000, 60.0)
    estimate = truth.copy()
    estimate[:100] += 4.0
    cfg = MetricConfig(fs_hz=fs, warm_up_s=0.1)
    metrics = compute_metrics(
        estimate,
        truth,
        0.0,
        0,
        cfg,
        roco_f_true=np.zeros_like(truth),
    )

    assert metrics["RMSE_HZ"]["value"] == 0.0
    assert metrics["DYN_RMSE_HZ"]["value"] is None
    assert metrics["DYN_RMSE_HZ"]["meta"]["window_samples"] == 0
    assert metrics["DYN_RFE_RMSE_HZS"]["value"] is None


def test_explicit_dynamic_window_is_clipped_after_warmup():
    fs = 1_000.0
    truth = np.full(1_000, 60.0)
    estimate = truth.copy()
    estimate[:100] += 99.0
    estimate[100:300] += 2.0
    cfg = MetricConfig(
        fs_hz=fs,
        warm_up_s=0.1,
        event_start_s=0.05,
        event_end_s=0.3,
        event_pre_s=0.05,
    )
    metrics = compute_metrics(
        estimate,
        truth,
        0.0,
        0,
        cfg,
        roco_f_true=np.zeros_like(truth),
    )

    assert metrics["DYN_RMSE_HZ"]["value"] == 2.0
    assert metrics["DYN_RMSE_HZ"]["meta"]["window_samples"] == 200
    assert metrics["DYN_RFE_RMSE_HZS"]["meta"]["window_samples"] == 195


def test_rocof_dynamic_mask_uses_full_even_width_smoothing_support():
    from openfreqbench.metrics.frequency import _rocof_dynamic_mask

    dynamic = np.zeros(400, dtype=bool)
    dynamic[100:300] = True
    selected = _rocof_dynamic_mask(dynamic, 399, smooth_w=4)

    assert np.flatnonzero(selected)[[0, -1]].tolist() == [102, 297]
    assert np.count_nonzero(selected) == 196


def test_metrics_config_accepts_and_validates_dynamic_window_overrides():
    cfg = MetricsCfg(event_pre_s=0.4, event_post_s=1.2)
    assert cfg.event_pre_s == 0.4
    assert cfg.event_post_s == 1.2
    with pytest.raises(ValueError):
        MetricsCfg(event_pre_s=-0.1)


def test_auto_detected_event_uses_reference_grid_after_latency_alignment():
    fs = 1_000.0
    truth = np.full(1_000, 60.0)
    truth[500:] = 65.0
    latency = 5
    estimate = np.r_[np.full(latency, 0.0), truth[:-latency]]
    estimate[400 + latency] += 2.0
    estimate[700 + latency] += 20.0
    cfg = MetricConfig(
        fs_hz=fs,
        warm_up_s=0.1,
        event_pre_s=0.1,
        event_post_s=0.2,
    )

    metrics = compute_metrics(
        estimate,
        truth,
        0.0,
        latency,
        cfg,
        roco_f_true=np.zeros_like(truth),
    )

    assert metrics["DYN_RMSE_HZ"]["value"] == pytest.approx(2.0 / np.sqrt(300))
    assert metrics["DYN_RMSE_HZ"]["meta"]["window_samples"] == 300


def test_short_trace_has_no_rocof_samples_beyond_reference_support():
    truth = np.full(3, 60.0)
    cfg = MetricConfig(
        fs_hz=1_000.0,
        warm_up_s=0.0,
        event_start_s=0.0,
        event_end_s=3.0,
    )

    metrics = compute_metrics(truth, truth, 0.0, 0, cfg)

    assert metrics["DYN_RFE_RMSE_HZS"]["value"] is None
    assert metrics["DYN_RFE_RMSE_HZS"]["meta"]["window_samples"] == 0


@pytest.mark.parametrize("intervals", [True, False])
@pytest.mark.parametrize("length", [19, 20])
def test_automatic_detector_includes_last_complete_persistence_window(
    intervals,
    length,
):
    truth = np.full(1000, 60.0)
    truth[-length:] = 65.0
    cfg = MetricConfig(fs_hz=1000.0, event_persist_s=0.02, event_pre_s=0.0)
    derivative = np.zeros(999 if intervals else 1000)
    result = compute_metrics(
        np.full(1000, 60.0),
        truth,
        0.0,
        0,
        cfg,
        roco_f_true=derivative,
    )
    metric = result["DYN_RMSE_HZ"]
    assert metric["meta"]["window_samples"] == (20 if length == 20 else 0)
    assert metric["value"] == (5.0 if length == 20 else None)


def test_no_extra_derivative_is_inferred_for_the_last_frequency_sample():
    from openfreqbench.metrics.frequency import _robust_event_index

    truth = np.full(1000, 60.0)
    dr = np.zeros(999)
    dr[-19:] = 1.0
    assert _robust_event_index(truth, 1000.0, 0.02, dr) is None
    dr[-20] = 1.0
    assert _robust_event_index(truth, 1000.0, 0.02, dr) == 979
    with pytest.raises(ValueError, match="N-1"):
        _robust_event_index(truth, 1000.0, 0.02, dr[:-1])
