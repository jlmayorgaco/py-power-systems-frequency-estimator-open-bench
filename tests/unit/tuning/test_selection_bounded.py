"""Opt-in ``measured-support-v2`` selection for smoke tuning (#345)."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any, ClassVar

import numpy as np
import pytest
from rich.console import Console
from scripts import selection345 as study, selection345_posthoc as posthoc
import typer
from typer.testing import CliRunner

from openfreqbench.cli.commands import smoke
from openfreqbench.core.registry import EstimatorRegistry, ScenarioRegistry
from openfreqbench.estimators.common.base import BaseEstimator, estimator_voltage
from openfreqbench.estimators.common.types import (
    EstimatorOutput,
    TuningParam,
    TuningSpec,
)
from openfreqbench.metrics.frequency import MetricConfig
from openfreqbench.runners.smoke_benchmark import (
    PairResult,
    SmokeResult,
    TuningResult,
    _grid_search,
)
from openfreqbench.tuning import selection
from tests.unit.tuning.test_selection_policy import _Dummy

V1, V2 = "measured-support-v1", "measured-support-v2"
TONE, STEP = "G1_E1_1_Pure_60Hz", "G2_E1_FreqStep"
ROOT = Path(__file__).parents[3]
EVIDENCE = ROOT / "docs/next/evidencia/selection345"
PROTOCOL = ROOT / "docs/next/protocols/selection345.json"
HOLD = 2500  # maximum_hold_s at 10 kHz


class _Held(_Dummy):
    """Adds substitutes that repeat one estimate to the #314 test estimator."""

    def reset(self) -> None:
        super().reset()
        self._since = 0

    def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput:
        mode = self._config["mode"]
        if mode not in ("frozen-valid", "refresh", "refresh-late"):
            return super().update(voltage, timestamp)
        output = super().update(voltage, timestamp)
        if self._frozen is None:
            if self._measured:
                self._frozen = round(output.frequency_hz, 3)
            return EstimatorOutput(self._frozen or 60.0, valid=self._measured)
        self._since += 1
        # The same old value, declared valid always or once per interval.
        period = {"frozen-valid": 1, "refresh": HOLD, "refresh-late": 2 * HOLD}[mode]
        return EstimatorOutput(self._frozen, valid=self._since % period == 0)


def _variant(base: type[BaseEstimator], params: list[TuningParam]) -> BaseEstimator:
    spec = classmethod(lambda cls: TuningSpec(params=params))
    cls: type[BaseEstimator] = type("_Variant", (base,), {"tuning_spec": spec})
    return cls()


def _held(*modes: str) -> BaseEstimator:
    cls: type[_Held] = type("_Variant", (_Held,), {"modes": modes})
    return cls()


def _search(
    estimator: BaseEstimator,
    policy: str = V2,
    scenario_id: str = TONE,
    seconds: float = 1.0,
    seeds: int = 1,
    fs_hz: int = 10_000,
    **cfg: Any,
) -> TuningResult:
    return _grid_search(
        scenario=ScenarioRegistry.build(
            scenario_id,
            {"T_s": seconds, "fs_hz": fs_hz},
        ),
        estimator=estimator,
        n_eval_seeds=seeds,
        seed_start=0,
        cfg=MetricConfig(fs_hz=float(fs_hz), **cfg),
        perturb_specs={},
        selection_policy=policy,
    )


def test_constants_match_the_registered_protocol() -> None:
    registered = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    assert registered["policy"] == selection.BOUNDED_POLICY
    assert registered["constants"] == {
        "minimum_coverage": selection.MINIMUM_COVERAGE,
        "probe_time_scale": selection.PROBE_TIME_SCALE,
        "probe_tolerance_hz": selection.PROBE_TOLERANCE_HZ,
        "maximum_hold_s": selection.MAXIMUM_HOLD_S,
        "minimum_scored_s": selection.MINIMUM_SCORED_S,
    }


# ── Hold rule ────────────────────────────────────────────────────────────────


class _Script(_Dummy):
    script: ClassVar[list[tuple[float, bool]]] = [
        (59.0, False),  # nothing measured yet
        (59.0, True),
        (59.0, False),
        (59.0, False),  # two samples old: the limit
        (59.0, False),  # expired
        (59.0, False),  # a repetition does not renew it
        (59.0, True),
        (59.0, False),
        (58.0, False),  # another value ends the hold
        (59.0, False),
    ]

    def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput:
        self._index += 1
        return EstimatorOutput(*self.script[self._index - 1])


def test_hold_expires_and_only_a_valid_sample_renews_it() -> None:
    estimator = _Script()
    for _ in range(2):  # the second pass must not inherit state
        bounded = selection.trace_support(estimator, np.zeros(10), 2)
        assert bounded.support.tolist() == [
            *(False, True, True, True, False),
            *(False, True, True, False, False),
        ]
    unbounded = selection.trace_support(estimator, np.zeros(10))
    assert unbounded.support.tolist() == [False, *[True] * 7, False, False]


def test_frozen_invalid_estimate_wins_under_v1_and_not_under_v2() -> None:
    before = _search(_held("frozen", "crossing"), V1)
    assert (before.best_params, before.best_score) == ({"mode": "frozen"}, 0.0)

    after = _search(_held("frozen", "crossing"))
    assert after.best_params == {"mode": "crossing"}
    (failure,) = after.failures
    assert (failure.stage, failure.error_type) == (
        "support",
        "InsufficientSupportError",
    )
    assert "repeated a value for over 2500 samples" in failure.diagnostic
    assert "not declared valid" not in failure.diagnostic


def test_value_refreshed_later_than_the_limit_is_rejected() -> None:
    result = _search(_held("refresh-late", "crossing"), seconds=2.0)
    assert result.best_params == {"mode": "crossing"}
    assert [f.stage for f in result.failures] == ["support"]


@pytest.mark.parametrize("scenario_id", [TONE, STEP])
def test_block_method_keeps_every_window(scenario_id: str) -> None:
    result = _search(EstimatorRegistry.build("Goertzel"), scenario_id=scenario_id)
    assert (result.failures, result.warm_up_samples) == ((), 2047)
    assert result.best_coverage == 1.0


@pytest.mark.parametrize(
    "mode",
    ["frozen-valid", "refresh", "weak", "nan-away", "deadband"],
)
def test_known_limit_substitute_that_still_wins_on_the_tone(mode: str) -> None:
    """Characterization of gaps in the registered rule. None of these is right.

    ``frozen-valid`` repeats one estimate and declares it valid. ``refresh``
    does so once every 0.25 s. The other three are the open gaps of #314.
    """
    result = _search(_held(mode, "crossing"))
    assert (result.best_params, result.failures) == ({"mode": mode}, ())


def test_known_limit_short_withdrawals_of_rdft_still_count() -> None:
    """Characterization: in-band-v1 withdraws RDFT for less than 0.25 s."""
    config = {"window_size": 64, "validity_policy": "in-band-v1"}
    voltage = np.sin(2 * np.pi * 60.0 * np.arange(5000) / 10_000.0)
    estimator = EstimatorRegistry.build("RDFT", config)
    valid = [estimator.update(float(v)).is_valid for v in voltage]
    trace = selection.trace_support(estimator, voltage, HOLD)
    assert np.mean(valid[1000:]) < 0.3
    assert trace.coverage(1000) == 1.0


@pytest.mark.parametrize(
    ("seconds", "wins"),
    [(0.2, True), (0.28, True), (0.5, False)],
)
def test_known_limit_frozen_estimate_wins_on_a_short_record(
    seconds: float,
    wins: bool,
) -> None:
    """Characterization: 0.25 s of hold can cover all that is scored."""
    result = _search(posthoc.repeater(0), seconds=seconds)
    assert result.best_params == {"period": 0 if wins else -1}


@pytest.mark.parametrize(("seconds", "wins"), [(0.65, True), (0.7, False)])
def test_known_limit_hold_started_in_the_warm_up_carries_over(
    seconds: float,
    wins: bool,
) -> None:
    """Characterization: frozen at sample 4000, scored from sample 4095."""
    estimator = posthoc.repeater(0, start=4000, declared=4095)
    result = _search(estimator, seconds=seconds)
    assert result.warm_up_samples == 4095
    assert result.best_params == {"period": 0 if wins else -1}


@pytest.mark.parametrize(("period", "wins"), [(2630, True), (2640, False)])
def test_known_limit_coverage_stretches_the_hold(period: int, wins: bool) -> None:
    """Characterization: 5 % of the samples may lack support, so 2630 passes."""
    result = _search(posthoc.repeater(period), seconds=2.0)
    assert result.best_params == {"period": period if wins else -1}


def test_known_limit_hold_rejects_a_goertzel_block_at_5_khz() -> None:
    """Characterization: 2048 samples last 0.41 s there, over the 0.25 s limit.

    The rejected window measures, and is more accurate than the one selected.
    """

    def tuned(policy: str, warm_up_s: float) -> TuningResult:
        estimator = EstimatorRegistry.build("Goertzel", {"fs": 5000.0})
        return _search(
            estimator,
            policy,
            seconds=3.0,
            fs_hz=5000,
            warm_up_s=warm_up_s,
        )

    long_v1, v2 = tuned(V1, 2047.5 / 5000), tuned(V2, 0.1)
    assert (long_v1.best_params, long_v1.failures) == ({"window_size": 2048}, ())
    assert v2.best_params == {"window_size": 1024}
    assert [f.parameters for f in v2.failures] == [{"window_size": 2048}]
    assert v2.best_score > 5 * long_v1.best_score


@pytest.mark.parametrize(("period", "wins"), [(1250, True), (2000, False)])
def test_hold_limit_is_a_duration(period: int, wins: bool) -> None:
    """At 5 kHz, 0.25 s are 1250 samples."""
    estimator = posthoc.repeater(period, fs_hz=5000)
    result = _search(estimator, seconds=3.0, fs_hz=5000)
    assert result.best_params == {"period": period if wins else -1}


def test_rejection_names_an_estimate_that_is_not_valid() -> None:
    """The hold limit takes no part when nothing is ever declared valid."""
    result = _search(_held("never-valid", "crossing"))
    (failure,) = result.failures
    assert "1.0000 not declared valid and finite" in failure.diagnostic
    assert "repeated" not in failure.diagnostic


# ── Warm-up ──────────────────────────────────────────────────────────────────


class _Window(_Dummy):
    """Measures after ``fill`` samples and declares a window of ``declared``."""

    @classmethod
    def default_config(cls) -> dict[str, Any]:
        return {**super().default_config(), "fill": 0, "declared": 0}

    def structural_latency_samples(self) -> int:
        if self._config["declared"] < 0:
            raise RuntimeError("no declared window")
        return int(self._config["declared"])

    def reset(self) -> None:
        super().reset()
        if self._config["fill"] == 99:
            raise ValueError("fill cannot be 99")

    def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput:
        output = super().update(voltage, timestamp)
        full = self._index > self._config["fill"]
        return EstimatorOutput(output.frequency_hz, valid=output.valid and full)


def _windows(*pairs: tuple[int, int]) -> BaseEstimator:
    """Grid over (fill, declared) pairs, written as one categorical parameter."""

    class _Paired(_Window):
        def reconfigure(self, config: dict[str, Any]) -> None:
            if "pair" in config:
                fill, declared = config["pair"]
                config = {**config, "fill": fill, "declared": declared}
            super().reconfigure(config)

    values = list(pairs)
    return _variant(
        _Paired,
        [TuningParam("pair", values[0], type="categorical", values=values)],
    )


@pytest.mark.parametrize("order", [1, -1])
def test_warm_up_covers_the_longest_window_of_the_grid(order: int) -> None:
    late = _windows(*[(500, 500), (3000, 3000)][::order])
    assert [f.parameters for f in _search(late, V1).failures] == [
        {"pair": (3000, 3000)},
    ]

    result = _search(late)
    assert (result.failures, result.warm_up_samples) == ((), 3000)
    assert result.best_coverage == 1.0


def test_configured_warm_up_is_a_minimum() -> None:
    result = _search(_windows((500, 500)), warm_up_s=0.2)
    assert result.warm_up_samples == 2000


def test_every_candidate_is_scored_on_the_same_samples() -> None:
    """The step lies inside the shared warm-up, so no candidate sees it."""
    result = _search(_windows((0, 0), (0, 6000)), scenario_id=STEP)
    trace = selection.trace_support(
        _windows((0, 0)),
        ScenarioRegistry.build(STEP).build().v[:, 0],
    )
    truth = ScenarioRegistry.build(STEP).build().f_true
    expected = np.sqrt(np.mean((trace.f_hat - truth)[6000:] ** 2))
    assert result.best_params == {"pair": (0, 0)}
    assert result.best_score == float(expected)


@pytest.mark.parametrize("bad", [(99, 4000), (0, -1)])
def test_candidate_without_a_readable_window_is_a_failed_trial(
    bad: tuple[int, int],
) -> None:
    result = _search(_windows((0, 300), bad))
    assert result.best_params == {"pair": (0, 300)}
    assert result.warm_up_samples == 1000
    (failure,) = result.failures
    assert (failure.stage, failure.parameters) == ("configure", {"pair": bad})


def test_known_limit_undeclared_window_is_still_rejected() -> None:
    """Characterization: the warm-up trusts the latency that is declared."""
    result = _search(_windows((0, 0), (3000, 0)))
    assert [f.stage for f in result.failures] == ["support"]


@pytest.mark.parametrize(("declared", "status"), [(4000, "ok"), (4001, "no_window")])
def test_short_record_ends_as_no_window(declared: int, status: str) -> None:
    estimator = _windows((0, 0), (0, declared))
    result = _search(estimator, seconds=0.5)
    assert (result.status, result.warm_up_samples) == (status, declared)
    if status == "ok":
        return
    assert (result.best_params, result.failures) == ({}, ())
    assert result.error is not None
    assert "Use a longer record" in result.error.diagnostic
    assert _search(estimator, V1, seconds=0.5).status == "ok"


@pytest.mark.parametrize("method", ["FFTPeak", "IpDFT"])
def test_long_windows_are_admitted_on_the_step(method: str) -> None:
    before, after = (
        _search(EstimatorRegistry.build(method), policy, STEP) for policy in (V1, V2)
    )
    late = {
        f.parameters["window_size"]
        for f in before.failures
        if f.parameters["window_size"] > 64
    }
    assert late == {"FFTPeak": {2048}, "IpDFT": {2048, 4096}}[method]
    assert {f.parameters["window_size"] for f in after.failures} <= {64}
    assert after.best_params["window_size"] == 2048


@pytest.mark.parametrize(("declared", "status"), [(1000, "ok"), (1001, "no_window")])
def test_minimum_record_is_a_duration(declared: int, status: str) -> None:
    """At 5 kHz, 0.1 s are 500 samples of the 1500 in this record."""
    estimator = posthoc.repeater(1, fs_hz=5000, declared=declared)
    assert _search(estimator, seconds=0.3, fs_hz=5000).status == status


def test_probe_starts_after_the_shared_warm_up() -> None:
    """The first candidate follows the input only before the shared start."""

    class _Early(_Window):
        def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput:
            output = super().update(voltage, timestamp)
            early = self._index <= 2000
            if self._config["mode"] == "early":
                return EstimatorOutput(output.frequency_hz if early else 60.0, True)
            return output

        @classmethod
        def default_config(cls) -> dict[str, Any]:
            return {**super().default_config(), "declared": 3000}

    modes = [
        TuningParam("mode", "early", type="categorical", values=["early", "crossing"]),
    ]
    result = _search(_variant(_Early, modes))
    assert (result.warm_up_samples, result.best_params) == (3000, {"mode": "crossing"})
    assert [f.stage for f in result.failures] == ["probe"]


@pytest.mark.parametrize("cause", ["scenario", "configure"])
def test_shared_warm_up_is_null_when_no_record_was_built(
    cause: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    estimator = _windows((99, 0) if cause == "configure" else (0, 0))
    scenario = ScenarioRegistry.build(TONE, {"T_s": 1.0})
    if cause == "scenario":

        def broken() -> None:
            raise ValueError("no record")

        monkeypatch.setattr(scenario, "build", broken)
    result = _grid_search(
        scenario=scenario,
        estimator=estimator,
        n_eval_seeds=1,
        seed_start=0,
        cfg=MetricConfig(fs_hz=10_000.0),
        perturb_specs={},
        selection_policy=V2,
    )
    expected = {"scenario": "scenario_failed", "configure": "no_result"}[cause]
    assert (result.status, result.warm_up_samples) == (expected, None)


def test_search_without_grid_has_no_shared_warm_up() -> None:
    result = _search(EstimatorRegistry.build("Baseline_Passthrough"))
    assert (result.status, result.warm_up_samples) == ("ok", None)


# ── Earlier policies ─────────────────────────────────────────────────────────


def _reference(method: str, params: dict[str, Any], policy: str) -> tuple[Any, ...]:
    """Earlier rules as on ``main`` at 91e2018, written without the runner."""
    waveform = ScenarioRegistry.build(STEP, {"T_s": 0.2}).build()
    estimator = EstimatorRegistry.build(method)
    estimator.set_params(**params)
    voltage = estimator_voltage(estimator, waveform.v)

    def trace(record: Any) -> tuple[Any, Any]:
        f_hat, support, held = [], [], None
        estimator._n_samples = 0
        estimator.reset()
        for i, sample in enumerate(record):
            estimator._n_samples += 1
            output = estimator.update(float(sample), timestamp=i * 1e-4)
            value = float(output.frequency_hz)
            supported = output.is_valid or value == held
            held = value if supported else None
            f_hat.append(value)
            support.append(supported)
        return np.array(f_hat), np.array(support)

    if policy == "legacy-v1":
        f_hat = estimator.run(voltage)
        support = np.ones(len(f_hat), dtype=bool)
    else:
        f_hat, support = trace(voltage)
        if np.mean(support[1000:]) < 0.95:
            return ("support",)
        grid = np.arange(len(voltage), dtype=float)
        slow, _ = trace(np.interp(grid * 0.95, grid, voltage))
        if np.all(np.abs(slow - f_hat)[1000:][support[1000:]] <= 1e-9):
            return ("probe",)
    error = (f_hat - waveform.f_true)[1000:][support[1000:]]
    score = float(np.sqrt(np.mean(error**2)))
    return ("ok", score) if np.isfinite(score) else ("metric",)


@pytest.mark.parametrize("policy", ["legacy-v1", V1])
@pytest.mark.parametrize("method", EstimatorRegistry.list_names())
def test_earlier_policies_match_an_independent_reference(
    method: str,
    policy: str,
) -> None:
    """First and last candidate of each grid, bit for bit.

    The full grids are in ``identidad.csv``: ``selection345 identity``.
    """
    candidates = study._candidates(method)
    for params in candidates[:: max(1, len(candidates) - 1)]:
        grid = [
            TuningParam(p.name, params[p.name], type=p.type, values=[params[p.name]])
            for p in EstimatorRegistry.get(method).tuning_ranges()
        ]
        result = _search(
            _variant(EstimatorRegistry.get(method), grid),
            policy,
            STEP,
            seconds=0.2,
        )
        found = (
            (result.failures[0].stage,)
            if result.failures
            else ("ok", result.best_score)
        )
        assert found == _reference(method, params, policy)
        assert result.warm_up_samples is None


def test_full_identity_table_has_no_difference() -> None:
    with (EVIDENCE / "identidad.csv").open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    tuned = {m: len(study._candidates(m)) for m in EstimatorRegistry.list_names()}
    counts = {(r["method"], r["policy"]): int(r["candidates"]) for r in rows}
    assert counts == {
        (method, policy): n
        for method, n in tuned.items()
        if n
        for policy in ("legacy-v1", V1)
    }
    assert all(r["sha256_main"] == r["sha256_branch"] for r in rows)


# ── Saved evidence ───────────────────────────────────────────────────────────


def test_split_grid_gives_the_same_winner_as_the_runner() -> None:
    """The study splits the grid, and hands the shared warm-up to each part."""
    with (EVIDENCE / study.WINNERS).open(encoding="utf-8") as stream:
        saved = {(r["case"], r["method"]): r for r in csv.DictReader(stream)}
    for method in ("FFTPeak", "Goertzel", "IpDFT", "Hilbert_IF"):
        result = _search(EstimatorRegistry.build(method), scenario_id=STEP)
        row = saved["step", method]
        assert json.loads(row["v2_params"]) == result.best_params
        assert float(row["v2_score_hz"]) == pytest.approx(result.best_score, rel=1e-3)
        assert int(row["warm_up_samples"]) == result.warm_up_samples


def test_saved_tables_match_the_code() -> None:
    """Recompute three fast methods. Winners there do not depend on rounding."""
    tables = study.study(["FFTPeak", "Goertzel", "IpDFT"], jobs=1)
    assert study.check(EVIDENCE, tables) == 0


def test_posthoc_tables_match_the_code() -> None:
    folder = ROOT / "docs/next/evidencia/selection345-posthoc"
    for name in ("retencion-corta.csv", "ventanas.csv", "calentamiento.csv"):
        with (folder / name).open(encoding="utf-8") as stream:
            old = list(csv.DictReader(stream))
        new = [
            {k: study._cell(v) for k, v in row.items()}
            for row in posthoc.TABLES[name]()
        ]
        assert len(old) == len(new)
        assert all(study._same(a[k], b[k]) for a, b in zip(old, new) for k in a)


# ── Reports ──────────────────────────────────────────────────────────────────


def _run_smoke(
    tmp_path: Path,
    policy: str,
    *options: str,
    scenarios: str = f"{{id: {STEP}}}, {{id: {TONE}, params: {{T_s: 0.5}}}}",
) -> tuple[Any, Any, str]:
    config = tmp_path / "smoke.yaml"
    config.write_text(
        "benchmark: {name: t, n_runs: 1, n_tune_eval: 1, "
        f"selection_policy: {policy}}}\n"
        f"scenarios: [{scenarios}]\n"
        "estimators: [{id: FFTPeak}]\n",
        encoding="utf-8",
    )
    app = typer.Typer()
    app.command()(smoke.smoke_cmd)
    args = [str(config), "--output", str(tmp_path), "--no-plots", *options]
    run = CliRunner().invoke(app, args, env={"COLUMNS": "200"})
    assert run.exit_code == 0, run.output
    reports = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(tmp_path.rglob("report.json"))
    ]
    summary = json.loads(next(tmp_path.rglob("summary.json")).read_text("utf-8"))
    return reports, summary, run.output


def test_reports_name_the_policy_and_the_warm_up(tmp_path: Path) -> None:
    reports, summary, _ = _run_smoke(tmp_path, V2)
    assert summary["schema_version"] == "2.4"
    for report in reports:
        assert report["schema_version"] == "2.4"
        assert report["tuning"]["selection_policy"] == V2
        assert report["tuning"]["warm_up_samples"] == 2047


@pytest.mark.parametrize(
    ("policy", "version"),
    [("legacy-v1", "2.3"), (V1, "2.3"), (V2, "2.4")],
)
def test_repeated_scenario_keeps_its_fields_under_every_policy(
    policy: str,
    version: str,
    tmp_path: Path,
) -> None:
    """The version is the highest that applies, and both sets of fields stay."""
    repeated = (
        f"{{id: {TONE}, params: {{T_s: 0.6}}}}, {{id: {TONE}, params: {{T_s: 0.5}}}}"
    )
    reports, summary, _ = _run_smoke(tmp_path, policy, scenarios=repeated)
    assert summary["schema_version"] == version
    assert len(reports) == 2
    for report in [*reports, *summary["pairs"]]:
        assert report["scenario_entry"].startswith(f"{TONE}__")
        assert {"scenario_params", "mc_perturbations"} <= set(report)
    for report in reports:
        assert report["schema_version"] == version
        assert ("warm_up_samples" in report["tuning"]) == (policy == V2)


def test_v1_report_keeps_its_shape(tmp_path: Path) -> None:
    reports, summary, _ = _run_smoke(tmp_path, V1)
    assert summary["schema_version"] == "2.2"
    assert all("warm_up_samples" not in r["tuning"] for r in reports)


def _table(
    monkeypatch: pytest.MonkeyPatch,
    legacy_windows: bool,
    **options: bool,
) -> list[list[str]]:
    def block(mean: float) -> dict[str, Any]:
        keys = ("mean", "median", "ci95_lo", "std", "cov")
        low = {k: mean for k in keys}
        return {**low, "max": 2 * mean, "p95": 2 * mean, "ci95_hi": 2 * mean}

    step = {"RMSE_HZ": block(0.01), "DYN_RMSE_HZ": block(0.5)}
    tone = {"RMSE_HZ": block(0.02), "DYN_RMSE_HZ": {"mean": None, "max": None}}
    tuning = TuningResult({}, 0.1, 1, 1)
    pairs = [
        PairResult("Step", "A", 1, tuning, [], step),
        PairResult("Tone", "A", 1, tuning, [], tone),
    ]
    stream = io.StringIO()
    monkeypatch.setattr(
        smoke,
        "console",
        Console(file=stream, width=200, legacy_windows=legacy_windows),
    )
    smoke._print_table(SmokeResult("t", pairs, ["Step", "Tone"], ["A"]), **options)
    # Rich draws the header with heavy borders, except on legacy Windows consoles.
    text = stream.getvalue().replace("┃", "│")
    lines = [line for line in text.splitlines() if "│" in line]
    return [[cell.strip() for cell in line.strip("│").split("│")] for line in lines]


# Captured from main at 91e2018. Rich reads "[mHz]" and "[us]" there as markup.
DEFAULT_TABLE = [
    ["", "", "RMSE", "", "", "", ""],
    ["Scenario", "Estimator", "mean±std", "p95 err", "CI95", "CoV", "Time/samp"],
    ["Step", "A", "10.000±10.000", "20.000", "[10.000, 20.000]", "0.0100", "nan"],
    ["Tone", "A", "20.000±20.000", "40.000", "[20.000, 40.000]", "0.0200", "nan"],
]


@pytest.mark.parametrize("legacy_windows", [True, False])
def test_dynamic_column_is_shown_only_on_request(
    monkeypatch: pytest.MonkeyPatch,
    legacy_windows: bool,
) -> None:
    assert _table(monkeypatch, legacy_windows) == DEFAULT_TABLE
    shown = _table(monkeypatch, legacy_windows, dynamic=True)
    assert [row[:-1] for row in shown] == DEFAULT_TABLE
    assert [row[-1] for row in shown] == [
        "DYN RMSE [mHz]",
        "mean/median/max",
        "500.000/500.000/1000.000",
        "no value",  # no event, so the metric of #332 has no window
    ]


def test_dynamic_flag_shows_the_reported_metric(tmp_path: Path) -> None:
    reports, summary, output = _run_smoke(tmp_path, "legacy-v1", "--dynamic")
    values = {r["scenario_id"]: r["aggregated"]["DYN_RMSE_HZ"] for r in reports}
    assert values[TONE]["mean"] is None or np.isnan(values[TONE]["mean"])
    assert f"{values[STEP]['mean'] * 1e3:.3f}/" in output
    assert "no value" in output
    assert "DYN_RMSE_HZ_mean" not in summary["pairs"][0]


@pytest.mark.parametrize("policy", ["legacy-v1", V1, V2])
def test_later_tuning_start_is_announced_only_under_v2(
    policy: str,
    tmp_path: Path,
) -> None:
    _, _, output = _run_smoke(tmp_path, policy)
    lines = [line for line in output.splitlines() if "tuning scored" in line]
    assert len(lines) == (2 if policy == V2 else 0)
    for line in lines:
        assert "from sample 2047, later than metrics.warm_up_s = 0.1" in line


def test_equal_tuning_start_is_not_announced(monkeypatch: pytest.MonkeyPatch) -> None:
    stream = io.StringIO()
    monkeypatch.setattr(smoke, "console", Console(file=stream, width=200))
    for samples in (None, 1000):
        tuning = TuningResult({}, 0.1, 1, 1, warm_up_samples=samples)
        pair = PairResult("Step", "A", 1, tuning, [], {})
        result = SmokeResult("t", [pair], ["Step"], ["A"])
        smoke._print_late_tuning(result, 0.1, 10_000.0)
    assert stream.getvalue() == ""


def test_dynamic_column_is_absent_by_default(tmp_path: Path) -> None:
    _, _, output = _run_smoke(tmp_path, "legacy-v1")
    assert "DYN" not in output
