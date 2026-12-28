"""
openfreqbench/runners/smoke_benchmark.py

SmokeBenchmarkRunner — NxM benchmark grid with per-pair grid-search tuning
and Monte Carlo perturbations.

Pipeline per (scenario, estimator) pair:
  1. Grid-search best estimator params using n_tune_eval seeds.
  2. Apply best params to estimator; record TuningResult.
  3. Run n_runs MC seeds with optional scenario perturbations.
  4. Aggregate full statistical block (mean, std, CI, percentiles, CoV).

Design principles:
  - Framework orchestrates; estimator.tuning_ranges() declares search space.
  - Scenario perturbation policy is separate from estimator tuning space.
  - Perturbations are relative to a snapshot of nominal params (no drift).
  - All timing is external (TimingHarness via TraceRunner).
"""

from __future__ import annotations

from collections.abc import Callable
import contextlib
from dataclasses import dataclass, field
import itertools
import logging
from typing import Any

import numpy as np

from openfreqbench.core.config_models import (
    EstimatorCfg,
    MCPerturbSpec,
    ScenarioCfg,
    scenario_entries,
)
from openfreqbench.core.registry import EstimatorRegistry, ScenarioRegistry
from openfreqbench.estimators._base import BaseEstimator
from openfreqbench.estimators.common.base import estimator_voltage
from openfreqbench.metrics.frequency import MetricConfig
from openfreqbench.runners.policy_defaults import ESTIMATOR_POLICY_DEFAULTS
from openfreqbench.runners.trace_runner import TraceResult, TraceRunner
from openfreqbench.scenarios._base import ScenarioBase
from openfreqbench.stats.aggregate import aggregate_monte_carlo
from openfreqbench.tuning.models import TuningFailure
from openfreqbench.tuning.selection import (
    BOUNDED_POLICY,
    LEGACY_POLICY,
    MAXIMUM_HOLD_S,
    MINIMUM_SCORED_S,
    longest_window,
    require_coverage,
    require_response,
    trace_support,
    uses_measured_support,
)

log = logging.getLogger("ofb.runners.smoke_benchmark")

# ─────────────────────────────────────────────────────────────────────────────
# Result dataclasses
# ─────────────────────────────────────────────────────────────────────────────


@dataclass
class TuningResult:
    """Records the outcome of grid-search tuning for one pair."""

    best_params: dict[str, Any]
    best_score: float  # RMSE_HZ on tuning seeds
    n_candidates: int  # total grid combos evaluated
    n_eval_seeds: int
    failures: tuple[TuningFailure, ...] = ()  # one per failed candidate
    # "ok", or why the pair has no result: "no_result" (no candidate could be
    # scored), "scenario_failed" or "no_window" (not the estimator's failure).
    status: str = "ok"
    error: TuningFailure | None = None  # pair-level reason, if any
    selection_policy: str = LEGACY_POLICY
    # Lowest coverage of the winner over the tuning seeds; None under legacy-v1.
    best_coverage: float | None = None
    # Warm-up shared by every candidate, in samples; None unless the policy is
    # "measured-support-v2" and a record was built.
    warm_up_samples: int | None = None

    @property
    def n_failed_trials(self) -> int:
        return len(self.failures)


@dataclass
class PairResult:
    """Results for one (scenario x estimator) pair."""

    scenario_id: str
    method_id: str
    n_runs: int
    tuning: TuningResult
    traces: list[TraceResult]
    aggregated: dict[str, dict[str, Any]]  # full stat blocks
    estimator_desc: dict[str, Any] = field(default_factory=dict)
    # Name of the recipe entry; see config_models.scenario_entries.
    scenario_entry: str = ""
    scenario_params: dict[str, Any] = field(default_factory=dict)
    scenario_perturbations: dict[str, Any] = field(default_factory=dict)
    # Known ``*_policy`` settings whose value differs from the estimator's default.
    estimator_policies: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.scenario_entry = self.scenario_entry or self.scenario_id

    @property
    def best_params(self) -> dict[str, Any]:
        return self.tuning.best_params

    @property
    def tune_score(self) -> float:
        return self.tuning.best_score


@dataclass
class SmokeResult:
    """Full smoke benchmark result: all pairs + metadata."""

    name: str
    pairs: list[PairResult]
    scenarios: list[str]  # entry names, equal to the ids unless one is repeated
    estimators: list[str]

    def get_pair(self, scenario_id: str, method_id: str) -> PairResult | None:
        for p in self.pairs:
            if p.scenario_entry == scenario_id and p.method_id == method_id:
                return p
        return None

    def metric_grid(
        self,
        metric: str,
        stat: str = "mean",
    ) -> dict[tuple[str, str], float | None]:
        """Return {(scenario_id, method_id): value} for a given metric/stat."""
        out: dict[tuple[str, str], float | None] = {}
        for p in self.pairs:
            val = p.aggregated.get(metric, {}).get(stat)
            out[(p.scenario_entry, p.method_id)] = val
        return out


# ─────────────────────────────────────────────────────────────────────────────
# Grid-search helper
# ─────────────────────────────────────────────────────────────────────────────


def _grid_search(
    scenario: ScenarioBase,
    estimator: BaseEstimator,
    n_eval_seeds: int,
    seed_start: int,
    cfg: MetricConfig,
    perturb_specs: dict[str, MCPerturbSpec],
    selection_policy: str = LEGACY_POLICY,
) -> TuningResult:
    """
    Cartesian grid search over estimator.tuning_ranges().

    Evaluates each candidate config on n_eval_seeds MC waveforms (with
    perturbations), averages RMSE, returns TuningResult.

    The objective is estimator.suggested_objective() — defaults to RMSE_HZ.

    A candidate that fails to configure, or fails on any seed, is recorded in
    ``TuningResult.failures`` and cannot be selected. ``status`` is
    ``no_result`` if no candidate can be selected, ``scenario_failed`` if
    ``scenario.build()`` raises, and ``no_window`` if the record has no samples
    to score after warm-up. In those cases ``best_params`` is empty, the score
    is NaN and the estimator keeps its original parameters.

    ``selection_policy`` "measured-support-v1" scores the supported samples of
    ``update()``. It also fails a candidate that covers too little of the record
    (stage ``support``) or ignores the input (stage ``probe``).
    "measured-support-v2" also limits how long a held value counts, and starts
    every candidate after the longest window of the grid. ``no_window`` then also
    covers a record with less than ``MINIMUM_SCORED_S`` left. See
    ``tuning.selection``.
    """
    measured = uses_measured_support(selection_policy)
    bounded = selection_policy == BOUNDED_POLICY
    definitions = estimator.tuning_ranges()
    n_candidates = 0

    if not definitions:
        return TuningResult(
            best_params=estimator._params.copy(),
            best_score=float("nan"),
            n_candidates=0,
            n_eval_seeds=n_eval_seeds,
            selection_policy=selection_policy,
        )

    param_names = [p.name for p in definitions]
    param_grids = [p.generate_grid() for p in definitions]
    combos = list(itertools.product(*param_grids))
    n_candidates = len(combos)

    # Snapshot nominal params for perturbation reference
    nominal_vals: dict[str, Any] = {}
    for alias, _spec in perturb_specs.items():
        attr = scenario.tuning_map.get(alias, alias)
        if hasattr(scenario, attr):
            nominal_vals[attr] = getattr(scenario, attr)

    best_score = float("inf")
    original_cfg = estimator._params.copy()
    best_cfg = original_cfg
    best_coverage: float | None = None
    warm_up_samples: int | None = None
    max_hold: int | None = None
    failures: list[TuningFailure] = []
    method_id = getattr(estimator, "NAME", type(estimator).__name__)

    def _abandon(status: str, error: TuningFailure | None) -> TuningResult:
        for attr, val in nominal_vals.items():
            setattr(scenario, attr, val)
        estimator.set_params(**original_cfg)
        return TuningResult(
            best_params={},
            best_score=float("nan"),
            n_candidates=n_candidates,
            n_eval_seeds=n_eval_seeds,
            failures=tuple(failures),
            status=status,
            error=error,
            selection_policy=selection_policy,
            warm_up_samples=warm_up_samples,
        )

    def _pair_error(stage: str, exc: Exception, seed: int) -> TuningFailure:
        log.warning(
            "%s: pair abandoned at %s: %s: %s",
            method_id,
            stage,
            type(exc).__name__,
            exc,
        )
        log.debug("pair error traceback", exc_info=exc)
        return TuningFailure.from_exception(method_id, {}, stage, exc, seed)

    def _record(
        params: dict[str, Any],
        stage: str,
        error: Exception,
        seed: int | None = None,
    ) -> None:
        failures.append(
            TuningFailure.from_exception(method_id, params, stage, error, seed),
        )
        log.warning(
            "%s: trial failed at %s with params=%s: %s: %s",
            method_id,
            stage,
            params,
            type(error).__name__,
            error,
        )
        log.debug("trial traceback", exc_info=error)

    if not combos:
        empty = ValueError("Tuning grid is empty")
        return _abandon(
            "no_result",
            TuningFailure.from_exception(method_id, {}, "configure", empty),
        )

    longest = 0
    if bounded:
        longest = longest_window(
            estimator,
            (dict(zip(param_names, vals)) for vals in combos),
            lambda: _inject_fs_hint(estimator, scenario),
        )

    for vals in combos:
        cfg_candidate = dict(zip(param_names, vals))
        try:
            estimator.set_params(**cfg_candidate)
            if bounded:  # fail here if the declared window cannot be read
                _inject_fs_hint(estimator, scenario)
                int(estimator.latency_samples)
        except Exception as exc:
            _record(cfg_candidate, "configure", exc)
            continue
        _inject_fs_hint(estimator, scenario)
        seed_scores = []
        coverages: list[float] = []
        for i in range(n_eval_seeds):
            seed = seed_start + i
            for attr, val in nominal_vals.items():
                setattr(scenario, attr, val)
            _apply_perturbations(
                scenario,
                perturb_specs,
                seed=seed,
                base_params=nominal_vals,
            )
            try:
                waveform = scenario.build()
            except Exception as exc:
                return _abandon("scenario_failed", _pair_error("build", exc, seed))
            wu = int(max(0.0, cfg.warm_up_s) * waveform.state.fs_hz)
            n_true = len(waveform.f_true)
            minimum = 3
            if bounded:
                fs_hz = waveform.state.fs_hz
                wu = warm_up_samples = max(wu, longest)
                max_hold = round(MAXIMUM_HOLD_S * fs_hz)
                minimum = max(minimum, round(MINIMUM_SCORED_S * fs_hz))
            if n_true < wu + minimum:
                message = f"No samples to score: {n_true} samples, {wu} of warm-up"
                if bounded:
                    message += (
                        f", at least {minimum} needed after the longest window of "
                        "the grid. Use a longer record"
                    )
                short = ValueError(message)
                return _abandon("no_window", _pair_error("window", short, seed))
            stage = "run"
            try:
                _inject_fs_hint(estimator, scenario)
                voltage = estimator_voltage(estimator, waveform.v)
                if measured:
                    trace = trace_support(estimator, voltage, max_hold)
                    f_hat = trace.f_hat
                    stage = "support"
                    coverages.append(require_coverage(trace, wu, max_hold))
                    if i == 0:
                        stage = "probe"
                        require_response(estimator, voltage, trace, wu)
                else:
                    f_hat = estimator.run(voltage)
                stage = "metric"
                n_sig = min(len(f_hat), n_true)
                if n_sig <= wu + 2:
                    raise ValueError("Too few samples after warm-up to score")
                err = f_hat[wu:n_sig] - waveform.f_true[wu:n_sig]
                if measured:
                    err = err[trace.support[wu:n_sig]]
                score = float(np.sqrt(np.mean(np.asarray(err, dtype=float) ** 2)))
                if not np.isfinite(score):
                    raise ValueError("Objective returned a nonfinite score")
                seed_scores.append(score)
            except Exception as exc:
                _record(cfg_candidate, stage, exc, seed)
                break
        else:
            mean_score = float(np.mean(seed_scores)) if seed_scores else float("inf")
            if mean_score < best_score:
                best_score = mean_score
                best_cfg = cfg_candidate.copy()
                best_coverage = min(coverages) if coverages else None

    if len(failures) == n_candidates:
        return _abandon("no_result", None)

    # Restore nominal scenario state
    for attr, val in nominal_vals.items():
        setattr(scenario, attr, val)

    estimator.set_params(**best_cfg)
    return TuningResult(
        best_params=best_cfg,
        best_score=best_score,
        n_candidates=n_candidates,
        n_eval_seeds=n_eval_seeds,
        failures=tuple(failures),
        selection_policy=selection_policy,
        best_coverage=best_coverage,
        warm_up_samples=warm_up_samples,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Perturbation helper
# ─────────────────────────────────────────────────────────────────────────────


def _apply_perturbations(
    scenario: ScenarioBase,
    specs: dict[str, MCPerturbSpec],
    seed: int,
    base_params: dict[str, Any],
) -> None:
    """
    Perturb scenario attributes in-place around nominal (base_params).

    Each spec: mode "rel" → delta ~ N(0, scale * |nominal|)
               mode "abs" → delta ~ N(0, scale)
    """
    if not specs:
        return
    rng = np.random.default_rng(seed & 0x7FFF_FFFF)
    for alias, spec in specs.items():
        attr = scenario.tuning_map.get(alias, alias)
        if not hasattr(scenario, attr):
            continue
        nominal = (
            float(base_params[attr])
            if attr in base_params
            else float(getattr(scenario, attr))
        )
        if spec.mode == "rel":
            delta = rng.normal(0.0, abs(spec.scale) * abs(nominal))
        else:
            delta = rng.normal(0.0, abs(spec.scale))
        setattr(scenario, attr, type(getattr(scenario, attr))(nominal + delta))


def _inject_fs_hint(estimator: BaseEstimator, scenario: ScenarioBase) -> None:
    """Inject fs_hz hint for FFT-based estimators that need it externally."""
    with contextlib.suppress(Exception):
        estimator._fs_hint = float(getattr(scenario, "fs_hz", 10_000.0))


# ─────────────────────────────────────────────────────────────────────────────
# Main runner
# ─────────────────────────────────────────────────────────────────────────────


class SmokeBenchmarkRunner:
    """
    Runs all scenario x estimator pairs with grid-search + MC perturbations.

    Architecture:
        - Framework orchestrates the outer loop.
        - estimator.tuning_ranges() declares the search space.
        - scenario mc_perturbations declares per-seed variability.
        - TraceRunner handles one seed (timing + metrics).
        - aggregate_monte_carlo computes full statistical block.
    """

    def __init__(
        self,
        n_runs: int = 30,
        seed_start: int = 0,
        n_tune_eval: int = 5,
        cfg: MetricConfig | None = None,
        verbose: bool = False,
        selection_policy: str = LEGACY_POLICY,
    ) -> None:
        uses_measured_support(selection_policy)  # reject an unknown name early
        self.n_runs = n_runs
        self.seed_start = seed_start
        self.n_tune_eval = n_tune_eval
        self.cfg = cfg or MetricConfig(fs_hz=10_000.0)
        self.verbose = verbose
        self.selection_policy = selection_policy
        self._trace_runner = TraceRunner(cfg=self.cfg)

    def run(
        self,
        scenario_cfgs: list[ScenarioCfg],
        estimator_cfgs: list[EstimatorCfg],
        scenario_registry: type[ScenarioRegistry],
        estimator_registry: type[EstimatorRegistry],
        name: str = "smoke",
        progress_cb: Callable[[str], None] | None = None,
    ) -> SmokeResult:
        """
        Run the full NxM benchmark.

        progress_cb: optional callable(label: str) called before each pair.

        An empty scenario or estimator list raises ``ValueError``, and a name
        that is not registered raises the registry's ``KeyError``, before any
        pair runs.
        """
        if not scenario_cfgs or not estimator_cfgs:
            raise ValueError("Need at least one scenario and one estimator")
        pairs: list[PairResult] = []
        scenario_ids = [s.id for s in scenario_cfgs]
        entries = scenario_entries(scenario_cfgs)
        estimator_ids = [e.id for e in estimator_cfgs]
        if len(estimator_ids) != len(set(estimator_ids)):
            raise ValueError(
                "Estimator IDs must be unique. Use one recipe per variant.",
            )
        for scenario_id in scenario_ids:
            scenario_registry.get(scenario_id)
        for estimator_id in estimator_ids:
            estimator_registry.get(estimator_id)

        for scen_cfg, entry in zip(scenario_cfgs, entries):
            perturbations = {
                k: v.model_dump() for k, v in scen_cfg.mc_perturbations.items()
            }
            for est_cfg in estimator_cfgs:
                label = f"{entry} x {est_cfg.id}"
                if progress_cb:
                    progress_cb(label)

                scenario = scenario_registry.build(
                    scen_cfg.id,
                    scen_cfg.params or None,
                )
                estimator = estimator_registry.build(
                    est_cfg.id,
                    est_cfg.params or None,
                )

                perturb_specs: dict[str, MCPerturbSpec] = dict(
                    scen_cfg.mc_perturbations,
                )
                _inject_fs_hint(estimator, scenario)
                # Read before tuning: best_params holds only the grid values.
                policies = {
                    key: value
                    for (name, key), default in ESTIMATOR_POLICY_DEFAULTS.items()
                    if name == estimator.NAME
                    and (value := estimator._params.get(key, default)) != default
                }

                # ── Step 1: Grid search ───────────────────────────────────────
                tuning = _grid_search(
                    scenario=scenario,
                    estimator=estimator,
                    n_eval_seeds=self.n_tune_eval,
                    seed_start=self.seed_start,
                    cfg=self.cfg,
                    perturb_specs=perturb_specs,
                    selection_policy=self.selection_policy,
                )

                if tuning.status != "ok":
                    # No configuration was selected, so there is nothing to run.
                    pairs.append(
                        PairResult(
                            scenario_id=scen_cfg.id,
                            scenario_entry=entry,
                            scenario_params=scen_cfg.params,
                            scenario_perturbations=perturbations,
                            method_id=est_cfg.id,
                            n_runs=0,
                            tuning=tuning,
                            traces=[],
                            aggregated={},
                            estimator_desc=estimator.__class__.descriptor(),
                            estimator_policies=policies,
                        ),
                    )
                    continue

                # ── Step 2: Reset scenario to nominal params ──────────────────
                if scen_cfg.params:
                    for k, v in scen_cfg.params.items():
                        if hasattr(scenario, k):
                            setattr(scenario, k, type(getattr(scenario, k))(v))

                # ── Step 3: MC runs with best params ──────────────────────────
                _inject_fs_hint(estimator, scenario)
                traces = self._run_mc(
                    scenario=scenario,
                    estimator=estimator,
                    perturb_specs=perturb_specs,
                    n_runs=self.n_runs,
                    seed_start=self.seed_start,
                )

                agg = aggregate_monte_carlo(
                    [t.metrics for t in traces],
                    cfg=self._trace_runner.cfg,
                )

                pairs.append(
                    PairResult(
                        scenario_id=scen_cfg.id,
                        scenario_entry=entry,
                        scenario_params=scen_cfg.params,
                        scenario_perturbations=perturbations,
                        method_id=est_cfg.id,
                        n_runs=len(traces),
                        tuning=tuning,
                        traces=traces,
                        aggregated=agg,
                        estimator_desc=estimator.__class__.descriptor(),
                        estimator_policies=policies,
                    ),
                )

        return SmokeResult(
            name=name,
            pairs=pairs,
            scenarios=entries,
            estimators=estimator_ids,
        )

    def _run_mc(
        self,
        scenario: ScenarioBase,
        estimator: BaseEstimator,
        perturb_specs: dict[str, MCPerturbSpec],
        n_runs: int,
        seed_start: int,
    ) -> list[TraceResult]:
        """Run n_runs seeds with per-seed perturbations from nominal params."""
        # Snapshot nominal before loop
        nominal_vals: dict[str, Any] = {}
        for alias in perturb_specs:
            attr = scenario.tuning_map.get(alias, alias)
            if hasattr(scenario, attr):
                nominal_vals[attr] = getattr(scenario, attr)

        traces = []
        for i in range(n_runs):
            seed = seed_start + i
            # Reset to nominal then perturb
            for attr, val in nominal_vals.items():
                setattr(scenario, attr, val)
            _apply_perturbations(
                scenario,
                perturb_specs,
                seed=seed,
                base_params=nominal_vals,
            )
            _inject_fs_hint(estimator, scenario)
            tr = self._trace_runner.run(scenario, estimator, seed=seed)
            traces.append(tr)

        # Restore nominal
        for attr, val in nominal_vals.items():
            setattr(scenario, attr, val)

        return traces
