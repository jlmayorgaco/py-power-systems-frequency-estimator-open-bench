"""Integration test: TraceRunner end-to-end."""

from __future__ import annotations

from openfreqbench.estimators.common.baseline_passthrough import BaselinePassthrough
from openfreqbench.estimators.zero_crossing import ZeroCrossingEstimator
from openfreqbench.metrics.frequency import MetricConfig
from openfreqbench.runners.trace_runner import TraceRunner
from openfreqbench.scenarios.g1.e2_pure_60hz import G1_E2_Pure_60Hz
from openfreqbench.scenarios.g2.e1_freq_step import G2_E1_FreqStep


def test_trace_runner_returns_result():
    scenario = G1_E2_Pure_60Hz(fs_hz=10_000.0, T_s=0.5)
    estimator = ZeroCrossingEstimator()
    cfg = MetricConfig(fs_hz=10_000.0, f_nom=60.0)
    result = TraceRunner(cfg=cfg).run(scenario, estimator, seed=0)
    assert result.metrics.get("RMSE_HZ") is not None


def test_trace_runner_dynamic_metric_is_event_only_after_warmup():
    scenario = G2_E1_FreqStep(
        fs_hz=1_000.0,
        T_s=2.0,
        f1_hz=60.0,
        f2_hz=65.0,
        step_frac=0.5,
    )
    cfg = MetricConfig(
        fs_hz=1_000.0,
        warm_up_s=0.1,
        event_start_s=1.0,
        event_pre_s=0.1,
        event_post_s=0.6,
    )
    result = TraceRunner(cfg=cfg).run(scenario, BaselinePassthrough(), seed=0)

    assert result.metrics["DYN_RMSE_HZ"]["value"] == (600 * 25 / 700) ** 0.5
    assert result.metrics["DYN_RMSE_HZ"]["meta"]["window_samples"] == 700
    assert result.metrics["DYN_RFE_RMSE_HZS"]["value"] == 0.0
