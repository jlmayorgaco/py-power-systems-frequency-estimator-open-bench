"""Opt-in ``measured-support-v1`` selection for smoke tuning (#314)."""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any, ClassVar

import numpy as np
from pydantic import ValidationError
import pytest
from scripts import selection314 as study
import typer
from typer.testing import CliRunner

from openfreqbench.cli.commands.smoke import smoke_cmd
from openfreqbench.core.config_models import BenchmarkConfig
from openfreqbench.core.registry import EstimatorRegistry, ScenarioRegistry
from openfreqbench.estimators.common.base import BaseEstimator
from openfreqbench.estimators.common.types import (
    EstimatorOutput,
    EstimatorSpec,
    TuningParam,
    TuningSpec,
)
from openfreqbench.metrics.frequency import MetricConfig
from openfreqbench.runners import smoke_benchmark
from openfreqbench.runners.smoke_benchmark import SmokeBenchmarkRunner, _grid_search
from openfreqbench.tuning import selection

MEASURED = "measured-support-v1"
TONE = "G1_E1_1_Pure_60Hz"
EVIDENCE = Path(__file__).parents[3] / "docs/next/evidencia"
PROTOCOL = Path(__file__).parents[3] / "docs/next/protocols/selection314.json"


class _Dummy(BaseEstimator):
    """Period between rising crossings, or a substitute chosen by ``mode``."""

    SPEC = EstimatorSpec(
        name="Dummy",
        family="test",
        family_path="test",
        complexity="O(1)",
        latency_type="causal",
    )
    modes: ClassVar[tuple[str, ...]] = ("nominal", "crossing")

    @classmethod
    def default_config(cls) -> dict[str, Any]:
        return {"fs": 10_000.0, "mode": "crossing"}

    @classmethod
    def tuning_spec(cls) -> TuningSpec:
        return TuningSpec(
            params=[
                TuningParam(
                    name="mode",
                    default="crossing",
                    type="categorical",
                    values=list(cls.modes),
                ),
            ],
        )

    def reset(self) -> None:
        self._previous = 0.0
        self._index = 0
        self._crossing: float | None = None
        self._hz = 60.0
        self._measured = False
        self._frozen: float | None = None

    def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput:
        self._index += 1
        fresh = False
        if self._previous < 0.0 <= voltage:
            offset = voltage / (voltage - self._previous)
            crossing = self._index - offset
            if self._crossing is not None:
                self._hz = self._config["fs"] / (crossing - self._crossing)
                self._measured = fresh = True
            self._crossing = crossing
        self._previous = voltage
        mode = self._config["mode"]
        if mode == "nominal":
            return EstimatorOutput(frequency_hz=60.0, valid=True)
        if mode == "never-valid":
            return EstimatorOutput(frequency_hz=60.0, valid=False)
        if mode == "weak":
            return EstimatorOutput(frequency_hz=60.0 + 1e-6 * voltage, valid=True)
        if mode == "frozen":  # one valid sample, then its value for ever, invalid
            if self._measured and self._frozen is None:
                self._frozen = round(self._hz, 3)
                return EstimatorOutput(frequency_hz=self._frozen, valid=True)
            return EstimatorOutput(self._frozen or 60.0, valid=False)
        if mode == "nan-away":
            near = abs(self._hz - 60.0) < 0.5
            return EstimatorOutput(60.0 if near else float("nan"), valid=True)
        if mode == "deadband":
            away = abs(self._hz - 60.0) > 2.0
            return EstimatorOutput(self._hz if away else 60.0, valid=True)
        if mode == "fresh-only":  # like Goertzel: valid once per estimate, then held
            return EstimatorOutput(frequency_hz=self._hz, valid=fresh)
        if mode == "exact":  # rounds the measurement, so it is right on the tone
            return EstimatorOutput(round(self._hz, 3), valid=self._measured)
        return EstimatorOutput(frequency_hz=self._hz, valid=self._measured)


def _dummy(*modes: str) -> _Dummy:
    cls: type[_Dummy] = type("_Variant", (_Dummy,), {"modes": modes})
    return cls()


def _search(
    estimator: BaseEstimator,
    policy: str = MEASURED,
    scenario_id: str = TONE,
    **params: Any,
) -> Any:
    return _grid_search(
        scenario=ScenarioRegistry.build(scenario_id, params or {"T_s": 0.5}),
        estimator=estimator,
        n_eval_seeds=2,
        seed_start=0,
        cfg=MetricConfig(fs_hz=10_000.0),
        perturb_specs={},
        selection_policy=policy,
    )


def _sine(hz: float, n: int = 3000) -> np.ndarray[Any, Any]:
    return np.sin(2 * np.pi * hz * np.arange(n) / 10_000.0)


def test_constants_match_the_registered_protocol() -> None:
    registered = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    assert registered["policy"] == selection.MEASURED_POLICY
    assert registered["constants"] == {
        "minimum_coverage": selection.MINIMUM_COVERAGE,
        "probe_time_scale": selection.PROBE_TIME_SCALE,
        "probe_tolerance_hz": selection.PROBE_TOLERANCE_HZ,
    }


def test_legacy_characterization_nominal_constant_wins() -> None:
    """Historical behaviour kept for reproduction. It is NOT a correct ranking."""
    result = _search(_dummy("nominal", "crossing"), "legacy-v1")
    assert (result.best_params, result.best_score) == ({"mode": "nominal"}, 0.0)
    assert (result.selection_policy, result.best_coverage) == ("legacy-v1", None)


@pytest.mark.parametrize(
    ("mode", "stage", "error"),
    [
        ("nominal", "probe", "UnresponsiveCandidateError"),
        ("never-valid", "support", "InsufficientSupportError"),
    ],
)
def test_nominal_constant_cannot_win(mode: str, stage: str, error: str) -> None:
    estimator = _dummy(mode, "crossing")
    result = _search(estimator)

    assert (result.status, result.best_params) == ("ok", {"mode": "crossing"})
    assert estimator._config["mode"] == "crossing"
    assert result.best_coverage == 1.0
    (failure,) = result.failures
    assert (failure.stage, failure.error_type, failure.seed) == (stage, error, 0)
    assert failure.parameters == {"mode": mode}


def test_accurate_candidate_is_not_disqualified() -> None:
    """An output equal to the reference at every sample is kept: it responds."""
    result = _search(_dummy("nominal", "exact"))
    assert (result.best_params, result.best_score) == ({"mode": "exact"}, 0.0)


def test_held_samples_count_as_support() -> None:
    result = _search(_dummy("fresh-only"))
    assert (result.status, result.best_coverage) == ("ok", 1.0)


def test_all_candidates_disqualified_gives_no_result() -> None:
    estimator = _dummy("nominal", "never-valid")
    result = _search(estimator)
    assert (result.status, result.best_params) == ("no_result", {})
    assert math.isnan(result.best_score)
    assert [f.stage for f in result.failures] == ["probe", "support"]
    assert (result.selection_policy, result.best_coverage) == (MEASURED, None)
    assert estimator._config["mode"] == "crossing"


@pytest.mark.parametrize("mode", ["frozen", "nan-away", "deadband"])
def test_known_limit_substitute_that_wins_on_the_tone(mode: str) -> None:
    """Characterization of gaps in the registered rule. None of these is right.

    ``frozen`` holds one estimate for the whole record, ``nan-away`` answers the
    probe with NaN and ``deadband`` is nominal unless the tone is 2 Hz away.
    """
    result = _search(_dummy(mode, "crossing"))
    assert (result.best_params, result.best_score) == ({"mode": mode}, 0.0)
    assert (result.best_coverage, result.failures) == (1.0, ())


def test_frozen_estimate_loses_when_the_frequency_changes() -> None:
    result = _search(_dummy("frozen", "crossing"), scenario_id="G2_E1_FreqStep")
    assert result.best_params == {"mode": "crossing"}


def test_known_limit_held_samples_undo_in_band_validity_of_rdft() -> None:
    """Characterization: RDFT holds its value while in-band-v1 withdraws it."""
    config = {"window_size": 64, "validity_policy": "in-band-v1"}
    voltage = _sine(60.0, 5000)
    estimator = EstimatorRegistry.build("RDFT", config)
    valid = [estimator.update(float(v)).is_valid for v in voltage]
    trace = selection.trace_support(estimator, voltage)
    assert np.mean(valid[1000:]) < 0.3
    assert trace.coverage(1000) == 1.0


def test_probe_runs_only_on_the_first_seed(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    monkeypatch.setattr(
        smoke_benchmark,
        "require_response",
        lambda *args: calls.append(args),
    )
    assert _search(_dummy("crossing")).n_eval_seeds == 2
    assert len(calls) == 1


def test_probe_ignores_unsupported_samples() -> None:
    """Only withdrawn samples follow the input, so nothing measured responds."""

    class _Withdrawn(_Dummy):
        def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput:
            self._index += 1
            if self._index % 100 == 0:
                return EstimatorOutput(frequency_hz=60.0 + voltage, valid=False)
            return EstimatorOutput(frequency_hz=60.0, valid=True)

    estimator, voltage = _Withdrawn(), _sine(60.0)
    trace = selection.trace_support(estimator, voltage)
    assert trace.coverage(1000) == pytest.approx(0.99)
    with pytest.raises(selection.UnresponsiveCandidateError):
        selection.require_response(estimator, voltage, trace, 1000)


def test_known_limit_weak_response_still_wins() -> None:
    """Characterization of a gap: 1e-6 Hz of ripple passes the probe and wins."""
    result = _search(_dummy("weak", "crossing"))
    assert result.best_params == {"mode": "weak"}


def test_known_limit_probe_does_not_require_a_tone() -> None:
    """Characterization: noise alone moves the output, so the probe accepts it."""
    noise = np.random.default_rng(314).normal(size=3000)
    estimator = _dummy("crossing")
    trace = selection.trace_support(estimator, noise)
    selection.require_response(estimator, noise, trace, 1000)


def test_known_limit_constant_voltage_disqualifies_everything() -> None:
    """A constant record is the same at any time scale, so nothing can respond."""
    estimator = EstimatorRegistry.build("SOGI_PLL")
    trace = selection.trace_support(estimator, np.ones(3000))
    with pytest.raises(selection.UnresponsiveCandidateError):
        selection.require_response(estimator, np.ones(3000), trace, 1000)


def test_search_without_grid_is_unchanged() -> None:
    result = _search(EstimatorRegistry.build("Baseline_Passthrough"))
    assert (result.status, result.n_candidates) == ("ok", 0)
    assert math.isnan(result.best_score)


@pytest.mark.parametrize("scenario_id", [TONE, "G2_E1_FreqStep"])
def test_fftpeak_window_without_bins_fails_at_support(scenario_id: str) -> None:
    result = _search(EstimatorRegistry.build("FFTPeak"), scenario_id=scenario_id)
    stages = {f.parameters["window_size"]: f.stage for f in result.failures}
    assert stages[64] == "support"
    assert result.best_params["window_size"] in (128, 256, 512, 1024)


@pytest.mark.parametrize("scenario_id", [TONE, "G2_E1_FreqStep"])
def test_dynamic_phasor_order_zero_fails_at_probe(scenario_id: str) -> None:
    result = _search(EstimatorRegistry.build("DynamicPhasor"), scenario_id=scenario_id)
    probed = [f.parameters["taylor_order"] for f in result.failures]
    assert probed == [0, 0, 0, 0]
    assert {f.stage for f in result.failures} == {"probe"}
    assert result.best_params["taylor_order"] > 0


@pytest.mark.parametrize("method", ["FFTPeak", "DynamicPhasor"])
def test_legacy_characterization_substitute_wins_on_the_tone(method: str) -> None:
    """The #308 defect, kept under the default policy. It is NOT a measurement."""
    result = _search(EstimatorRegistry.build(method), "legacy-v1")
    expected = {
        "FFTPeak": {"window_size": 64},
        "DynamicPhasor": {"window_size": 128, "taylor_order": 0},
    }
    assert (result.best_params, result.best_score) == (expected[method], 0.0)


def test_estimator_validity_policy_reaches_the_score() -> None:
    """At 60 Hz, in-band-v1 withdraws samples of FFTPeak with 128 samples."""
    voltage = _sine(60.0, 5000)
    legacy, strict = (
        selection.trace_support(
            EstimatorRegistry.build(
                "FFTPeak",
                {"window_size": 128, "validity_policy": policy},
            ),
            voltage,
        )
        for policy in ("legacy-v1", "in-band-v1")
    )
    np.testing.assert_array_equal(legacy.f_hat, strict.f_hat)
    assert legacy.coverage(1000) == 1.0
    assert strict.coverage(1000) < selection.MINIMUM_COVERAGE


def test_support_needs_a_finite_valid_origin() -> None:
    class _Script(_Dummy):
        script: ClassVar[list[tuple[float, bool]]] = [
            (60.0, False),
            (float("nan"), True),
            (59.0, True),
            (59.0, False),
            (60.0, False),
            (59.0, False),
        ]

        def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput:
            self._index += 1
            return EstimatorOutput(*self.script[self._index - 1])

    trace = selection.trace_support(_Script(), np.zeros(6))
    assert trace.support.tolist() == [False, False, True, True, False, False]


@pytest.mark.parametrize("method", ["ZeroCrossing", "SRF_PLL", "Prony", "EKF_Freq"])
def test_trace_matches_run_and_resets(method: str) -> None:
    estimator = EstimatorRegistry.build(method)
    voltage = _sine(59.0)
    expected = estimator.run(voltage)
    for _ in range(2):  # the second pass must not inherit state
        trace = selection.trace_support(estimator, voltage)
        np.testing.assert_array_equal(trace.f_hat, expected)


def test_slow_down_lowers_every_frequency_and_keeps_the_shape() -> None:
    slowed = selection.slow_down(_sine(60.0))
    np.testing.assert_allclose(slowed, _sine(57.0), atol=2e-4)
    stacked = selection.slow_down(np.stack([_sine(60.0), _sine(50.0)], axis=1))
    assert stacked.shape == (3000, 2)
    np.testing.assert_array_equal(stacked[:, 0], slowed)


def test_unknown_policy_is_rejected() -> None:
    with pytest.raises(ValueError, match="Unknown selection_policy"):
        SmokeBenchmarkRunner(selection_policy="measured")
    with pytest.raises(ValidationError):
        BenchmarkConfig.model_validate({"benchmark": {"selection_policy": "measured"}})


@pytest.mark.parametrize(
    ("policy", "version"),
    [(None, "2.0"), ("legacy-v1", "2.0"), (MEASURED, "2.2")],
)
def test_reports_name_the_policy(
    policy: str | None,
    version: str,
    tmp_path: Path,
) -> None:
    line = f", selection_policy: {policy}" if policy else ""
    config = tmp_path / "smoke.yaml"
    config.write_text(
        f"benchmark: {{name: t, n_runs: 1, n_tune_eval: 1{line}}}\n"
        f"scenarios: [{{id: {TONE}, params: {{T_s: 0.5}}}}]\n"
        "estimators: [{id: FFTPeak}]\n",
        encoding="utf-8",
    )
    app = typer.Typer()
    app.command()(smoke_cmd)
    run = CliRunner().invoke(
        app,
        [str(config), "--output", str(tmp_path), "--no-plots"],
    )
    assert run.exit_code == 0, run.output
    report, summary = (
        json.loads(next(tmp_path.rglob(name)).read_text(encoding="utf-8"))
        for name in ("report.json", "summary.json")
    )
    assert report["schema_version"] == summary["schema_version"] == version
    if version == "2.0":
        assert set(report["tuning"]) == {
            "best_params",
            "best_score_hz",
            "n_candidates",
            "n_eval_seeds",
        }
        assert "tune_selection_policy" not in summary["pairs"][0]
        return
    assert report["tuning"]["selection_policy"] == MEASURED
    assert report["tuning"]["best_coverage"] >= selection.MINIMUM_COVERAGE
    assert report["tuning"]["failures"][0]["stage"] == "support"
    assert summary["pairs"][0]["tune_selection_policy"] == MEASURED


def test_saved_tables_match_the_code() -> None:
    """Recompute three fast methods. Winners there do not depend on rounding."""
    rows = study.evaluate(["FFTPeak", "Goertzel", "IpDFT"], jobs=1, both=True)
    assert study.check(EVIDENCE, study.tables(rows, historical_windows=True)) == 0


def test_current_selection_report_does_not_score_startup():
    params = {"window_size": 1024}
    current = study._reported("tone", "FFTPeak", params)
    archived = study._reported("tone", "FFTPeak", params, historical_windows=True)
    assert current[0] == archived[0]
    assert current[1] is None
    assert archived[1] is not None and archived[1] > 0


def test_saved_tables_cover_every_method_with_a_grid() -> None:
    with (EVIDENCE / study.SUMMARY).open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    tuned = {m for m in EstimatorRegistry.list_names() if study._candidates(m)}
    for case in ("tone", "step"):
        assert {r["method"] for r in rows if r["case"] == case} == tuned
