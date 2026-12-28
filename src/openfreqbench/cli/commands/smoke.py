"""
ofb smoke <config.yaml>

Full smoke benchmark:
  - grid-search tuning per (scenario x estimator) pair
  - 30 Monte Carlo runs per pair with scenario perturbations
  - full statistical aggregation (mean/std/CI/percentiles/CoV)
  - IEEE-grade output figures
  - structured artifact layout: raw/ reports/ figures/

Output directory layout:
  <output_dir>/<benchmark_name>/<timestamp>/
    raw/
      <scenario_id>/<estimator_id>/
        seed_NNNN.json           ← per-seed raw trace metrics
    reports/
      <scenario_id>/<estimator_id>/
        report.json              ← full aggregated stats + tuning info
      summary.json               ← cross-pair comparison table
    figures/
      scenario_overview.png
      benchmark_grid.png
      mc_distributions.png
      metric_heatmap_rmse.png

A scenario listed with different parameters is written to
``<scenario_id>__<hash>`` instead of ``<scenario_id>``, and its reports add
``scenario_entry``, ``scenario_params`` and ``mc_perturbations``, and those
documents have ``schema_version`` 2.3.

Exit codes:
  0  every pair produced a result (some tuning trials may have failed)
  1  no pair produced a result, the config could not be read, its scenario or
     estimator list is empty, or it names an unregistered one (in the last three
     cases nothing is run or written)
  3  some pairs produced a result and others did not
"""

from __future__ import annotations

import contextlib
from dataclasses import asdict
import difflib
import json
from pathlib import Path
import time
from typing import Annotated, Any

from rich.console import Console
from rich.markup import escape
from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.table import Table
import typer

from openfreqbench.application.identity import digest
from openfreqbench.core.config_models import (
    BenchmarkConfig,
    ScenarioCfg,
    load_config,
    scenario_entries,
)
from openfreqbench.core.registry import EstimatorRegistry, ScenarioRegistry
from openfreqbench.estimators.common.base import estimator_voltage
from openfreqbench.metrics.frequency import MetricConfig
from openfreqbench.runners.policy_defaults import validate_estimator_entries
from openfreqbench.runners.smoke_benchmark import (
    PairResult,
    SmokeBenchmarkRunner,
    SmokeResult,
)
from openfreqbench.tuning.selection import BOUNDED_POLICY, LEGACY_POLICY

console = Console()

_KEY_METRICS = (
    "RMSE_HZ",
    "MAE_HZ",
    "BIAS_HZ",
    "FE_MAX_MHZ",
    "TIME_PER_SAMPLE_US",
    "LATENCY_SAMPLES",
)


def _name_key(name: str) -> list[str]:
    """Ignore case and the order of underscore-separated parts."""
    return sorted(name.casefold().split("_"))


def unknown_names(cfg: BenchmarkConfig) -> list[str]:
    """One message per unregistered scenario or estimator name in ``cfg``."""
    problems = []
    for kind, ids, known in (
        ("scenario", [s.id for s in cfg.scenarios], ScenarioRegistry.list_names()),
        ("estimator", [e.id for e in cfg.estimators], EstimatorRegistry.list_names()),
    ):
        for name in dict.fromkeys(ids):
            if name not in known:
                same = [k for k in known if _name_key(k) == _name_key(name)]
                close = list(
                    dict.fromkeys(same + difflib.get_close_matches(name, known)),
                )
                hint = f" (close matches: {', '.join(close)})" if close else ""
                problems.append(f"unknown {kind} {name!r}{hint}")
    return problems


def print_repeated_entries(
    out: Console,
    scenarios: list[ScenarioCfg],
    entries: list[str],
    *,
    perturbed: bool = True,
) -> None:
    """List what each ``<id>__<hash>`` name of a repeated scenario stands for."""
    named = {e: s for e, s in zip(entries, scenarios) if e != s.id}
    for entry, scenario in named.items():
        text = f"  {entry}: params={scenario.params}"
        if perturbed and scenario.mc_perturbations:
            specs = {k: v.model_dump() for k, v in scenario.mc_perturbations.items()}
            text += f" mc_perturbations={specs}"
        out.print(escape(text), soft_wrap=True, highlight=False)


def smoke_cmd(
    config: Annotated[Path, typer.Argument(help="Path to benchmark YAML.")],
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Override output root."),
    ] = None,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Validate config and exit."),
    ] = False,
    no_plots: Annotated[
        bool,
        typer.Option("--no-plots", help="Skip figure generation."),
    ] = False,
    dynamic: Annotated[
        bool,
        typer.Option(
            "--dynamic",
            help="Also show DYN_RMSE_HZ, the error in the event window.",
        ),
    ] = False,
) -> None:
    """Run a smoke benchmark: grid-search tuning + Monte Carlo per pair."""
    if not config.exists():
        console.print(f"[red]Config not found:[/red] {config}")
        raise typer.Exit(code=1)
    try:
        cfg = load_config(config)
    except Exception as exc:
        console.print(f"[red]Config parse error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    problems = [
        f"the {kind} list is empty"
        for kind, items in (
            ("scenarios", cfg.scenarios),
            ("estimators", cfg.estimators),
        )
        if not items
    ] + unknown_names(cfg)
    if not problems:
        try:
            validate_estimator_entries(cfg.estimators)
        except (KeyError, ValueError) as exc:
            problems.append(str(exc))
    if problems:
        console.print(f"[red]Invalid config:[/red] {config}")
        for problem in problems:
            console.print(escape(problem), soft_wrap=True, highlight=False)
        raise typer.Exit(code=1)

    ts = time.strftime("%Y%m%d_%H%M%S", time.gmtime())
    root = Path(output or cfg.benchmark.output_dir)
    run_dir = root / cfg.benchmark.name / ts
    raw_dir = run_dir / "raw"
    rep_dir = run_dir / "reports"
    fig_dir = run_dir / "figures"
    for d in (raw_dir, rep_dir, fig_dir):
        d.mkdir(parents=True, exist_ok=True)

    console.print(
        f"\n[bold cyan]OpenFreqBench Smoke[/bold cyan] — {cfg.benchmark.name}",
    )
    console.print(f"  Scenarios  : {[s.id for s in cfg.scenarios]}")
    console.print(f"  Estimators : {[e.id for e in cfg.estimators]}")
    console.print(f"  n_runs     : {cfg.benchmark.n_runs}")
    console.print(f"  n_tune_eval: {cfg.benchmark.n_tune_eval}")
    if cfg.benchmark.selection_policy != LEGACY_POLICY:
        console.print(f"  selection  : {cfg.benchmark.selection_policy}")
    console.print(f"  output     : {run_dir}\n")
    print_repeated_entries(console, cfg.scenarios, scenario_entries(cfg.scenarios))

    if dry_run:
        console.print("[yellow]Dry-run — exiting.[/yellow]")
        return

    metric_cfg = MetricConfig(
        fs_hz=cfg.metrics.fs_hz,
        f_nom=cfg.metrics.f_nom,
        warm_up_s=cfg.metrics.warm_up_s,
        event_pre_s=cfg.metrics.event_pre_s,
        event_post_s=cfg.metrics.event_post_s,
        ieee_fe_limit_mhz=cfg.metrics.ieee_fe_limit_mhz,
        ieee_rfe_limit_hzs=cfg.metrics.ieee_rfe_limit_hzs,
    )

    runner = SmokeBenchmarkRunner(
        n_runs=cfg.benchmark.n_runs,
        seed_start=cfg.benchmark.seed_start,
        n_tune_eval=cfg.benchmark.n_tune_eval,
        cfg=metric_cfg,
        verbose=False,
        selection_policy=cfg.benchmark.selection_policy,
    )

    with Progress(
        SpinnerColumn(),
        TextColumn("[cyan]{task.description}"),
        TimeElapsedColumn(),
        console=console,
        transient=True,
    ) as prog:
        task_id = prog.add_task("Starting...", total=None)

        def _on_pair(label: str) -> None:
            prog.update(task_id, description=label)

        result: SmokeResult = runner.run(
            scenario_cfgs=cfg.scenarios,
            estimator_cfgs=cfg.estimators,
            scenario_registry=ScenarioRegistry,
            estimator_registry=EstimatorRegistry,
            name=cfg.benchmark.name,
            progress_cb=_on_pair,
        )

    # ── Save raw per-seed traces ──────────────────────────────────────────────
    scenario_by_entry = dict(
        zip(scenario_entries(cfg.scenarios), cfg.scenarios),
    )
    estimator_by_id = {estimator.id: estimator for estimator in cfg.estimators}
    for pair in result.pairs:
        pair_raw = raw_dir / pair.scenario_entry / pair.method_id
        pair_raw.mkdir(parents=True, exist_ok=True)
        for tr in pair.traces:
            seed_doc = {
                "scenario_id": tr.scenario_id,
                "method_id": tr.method_id,
                "seed": tr.seed,
                "exec_time_s": float(tr.exec_time_s),
                "latency_samples": int(tr.latency_samples),
                "metrics": {
                    k: v
                    for k, v in tr.metrics.items()
                    if isinstance(v, dict) and "value" in v
                },
            }
            fname = pair_raw / f"seed_{tr.seed:04d}.json"
            fname.write_text(
                json.dumps(seed_doc, indent=2, default=str),
                encoding="utf-8",
            )

    # ── Save per-pair aggregated reports ──────────────────────────────────────
    for pair in result.pairs:
        pair_rep = rep_dir / pair.scenario_entry / pair.method_id
        pair_rep.mkdir(parents=True, exist_ok=True)

        report = _build_pair_report(
            pair,
            cfg.benchmark.n_runs,
            cfg.benchmark.seed_start,
            ts,
        )
        scenario_cfg = scenario_by_entry[pair.scenario_entry]
        estimator_cfg = estimator_by_id[pair.method_id]
        report["artifact_identity"] = digest(
            {
                "schema": "smoke-pair-v1",
                "scenario_entry": pair.scenario_entry,
                "scenario_params": scenario_cfg.params,
                "mc_perturbations": {
                    key: value.model_dump()
                    for key, value in scenario_cfg.mc_perturbations.items()
                },
                "estimator_id": pair.method_id,
                "estimator_params": estimator_cfg.params,
                "best_params": pair.best_params,
                "n_runs": cfg.benchmark.n_runs,
                "seed_start": cfg.benchmark.seed_start,
                "n_tune_eval": cfg.benchmark.n_tune_eval,
                "selection_policy": cfg.benchmark.selection_policy,
                "metrics": cfg.metrics.model_dump(),
            },
        )
        (pair_rep / "report.json").write_text(
            json.dumps(report, indent=2, default=str),
            encoding="utf-8",
        )

    # ── Save cross-pair summary ────────────────────────────────────────────────
    summary = _build_summary(result, cfg, ts)
    (rep_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, default=str),
        encoding="utf-8",
    )

    # ── Rich summary table ─────────────────────────────────────────────────────
    _print_table(result, dynamic=dynamic)
    _print_late_tuning(result, cfg.metrics.warm_up_s, cfg.metrics.fs_hz)

    # ── Figures ───────────────────────────────────────────────────────────────
    do_plots = not no_plots and (cfg.benchmark.plots or True)
    if do_plots:
        _generate_smoke_plots(cfg, result, metric_cfg, fig_dir, ts)

    exit_code = _exit_code(result)
    headline = {
        0: "[bold green]Smoke complete.[/bold green]",
        1: "[bold red]Smoke failed: no pair produced a result.[/bold red]",
        3: "[bold yellow]Smoke incomplete: some pairs have no result.[/bold yellow]",
    }[exit_code]
    console.print(f"\n{headline}  Output: {run_dir.resolve()}")
    console.print(
        f"  raw/     : {(raw_dir.stat().st_size if False else 'per-seed JSONs')}",
    )
    console.print(f"  reports/ : {len(result.pairs)} pair reports + summary.json")
    console.print(f"  figures/ : {'saved' if do_plots else 'skipped'}")
    if exit_code:
        raise typer.Exit(code=exit_code)


def _exit_code(result: SmokeResult) -> int:
    n_missing = sum(pair.tuning.status != "ok" for pair in result.pairs)
    if not n_missing:
        return 0
    return 1 if n_missing == len(result.pairs) else 3


def _has_tuning_problem(pair: PairResult) -> bool:
    return pair.tuning.status != "ok" or bool(pair.tuning.failures)


def _schema_version(pairs: list[PairResult]) -> str:
    """Highest version that applies to any pair; the lower fields are kept.

    2.4 marks "measured-support-v2", 2.3 a repeated scenario, 2.2
    "measured-support-v1", 2.1 the failure fields, and 2.0 none of these.
    """
    if any(p.tuning.selection_policy == BOUNDED_POLICY for p in pairs):
        return "2.4"
    if any(p.scenario_entry != p.scenario_id for p in pairs):
        return "2.3"
    if any(p.tuning.selection_policy != LEGACY_POLICY for p in pairs):
        return "2.2"
    return "2.1" if any(map(_has_tuning_problem, pairs)) else "2.0"


# ─────────────────────────────────────────────────────────────────────────────
# Report builders
# ─────────────────────────────────────────────────────────────────────────────


def _build_pair_report(
    pair: PairResult,
    n_runs: int,
    seed_start: int,
    ts: str,
) -> dict[str, Any]:
    per_seed = []
    for tr in pair.traces:
        row: dict[str, Any] = {"seed": tr.seed}
        for key in _KEY_METRICS:
            v = tr.metrics.get(key, {})
            row[key] = v.get("value") if isinstance(v, dict) else None
        per_seed.append(row)

    ok = pair.tuning.status == "ok"
    tuning: dict[str, Any] = {
        "best_params": pair.tuning.best_params,
        "best_score_hz": pair.tuning.best_score if ok else None,
        "n_candidates": pair.tuning.n_candidates,
        "n_eval_seeds": pair.tuning.n_eval_seeds,
    }
    # Added only on failure, so failure-free reports keep their previous shape.
    if _has_tuning_problem(pair):
        error = pair.tuning.error
        tuning["status"] = pair.tuning.status
        tuning["n_failed_trials"] = pair.tuning.n_failed_trials
        tuning["failures"] = [asdict(f) for f in pair.tuning.failures]
        tuning["error"] = asdict(error) if error else None
    if pair.tuning.selection_policy != LEGACY_POLICY:
        tuning["selection_policy"] = pair.tuning.selection_policy
        tuning["best_coverage"] = pair.tuning.best_coverage
    if pair.tuning.selection_policy == BOUNDED_POLICY:
        tuning["warm_up_samples"] = pair.tuning.warm_up_samples

    report = {
        "schema_version": _schema_version([pair]),
        "timestamp": ts,
        "scenario_id": pair.scenario_id,
        "method_id": pair.method_id,
        "n_runs": n_runs if ok else 0,
        "seed_start": seed_start,
        "estimator": pair.estimator_desc,
        "tuning": tuning,
        "aggregated": pair.aggregated,
        "per_seed": per_seed,
    }
    report.update(_entry_fields(pair))
    if pair.estimator_policies:
        report["estimator_policies"] = pair.estimator_policies
    return report


def _entry_fields(pair: PairResult) -> dict[str, Any]:
    """Tell repeated scenarios apart; other reports keep their previous shape."""
    if pair.scenario_entry == pair.scenario_id:
        return {}
    return {
        "scenario_entry": pair.scenario_entry,
        "scenario_params": pair.scenario_params,
        "mc_perturbations": pair.scenario_perturbations,
    }


def _build_summary(
    result: SmokeResult,
    cfg: BenchmarkConfig,
    ts: str,
) -> dict[str, Any]:
    pairs_summary = []
    for pair in result.pairs:
        agg = pair.aggregated
        entry: dict[str, Any] = {
            "scenario_id": pair.scenario_id,
            "method_id": pair.method_id,
            "best_params": pair.best_params,
            "tune_score_hz": pair.tune_score if pair.tuning.status == "ok" else None,
            "n_runs": pair.n_runs,
        }
        entry.update(_entry_fields(pair))
        if _has_tuning_problem(pair):
            entry["tune_status"] = pair.tuning.status
            entry["tune_failed_trials"] = pair.tuning.n_failed_trials
        if pair.tuning.selection_policy != LEGACY_POLICY:
            entry["tune_selection_policy"] = pair.tuning.selection_policy
        if pair.estimator_policies:
            entry["estimator_policies"] = pair.estimator_policies
        for metric in ("RMSE_HZ", "MAE_HZ", "FE_MAX_MHZ", "TIME_PER_SAMPLE_US"):
            block = agg.get(metric, {})
            entry[f"{metric}_mean"] = block.get("mean")
            entry[f"{metric}_std"] = block.get("std")
            entry[f"{metric}_p95"] = block.get("p95")
            entry[f"{metric}_ci95_lo"] = block.get("ci95_lo")
            entry[f"{metric}_ci95_hi"] = block.get("ci95_hi")
            entry[f"{metric}_cov"] = block.get("cov")
        pairs_summary.append(entry)

    return {
        "schema_version": _schema_version(result.pairs),
        "name": result.name,
        "timestamp": ts,
        "scenarios": result.scenarios,
        "estimators": result.estimators,
        "n_runs": cfg.benchmark.n_runs,
        "n_tune_eval": cfg.benchmark.n_tune_eval,
        "pairs": pairs_summary,
    }


def _print_table(result: SmokeResult, *, dynamic: bool = False) -> None:
    tbl = Table(
        "Scenario",
        "Estimator",
        "RMSE [mHz]\nmean±std",
        "p95 err [mHz]",
        "CI95 [mHz]",
        "CoV",
        "Time/samp [us]",
    )
    if dynamic:
        tbl.add_column(escape("DYN RMSE [mHz]") + "\nmean/median/max")
    for pair in result.pairs:
        agg = pair.aggregated
        rmse_blk = agg.get("RMSE_HZ", {})
        tps_blk = agg.get("TIME_PER_SAMPLE_US", {})

        def _f(v: float | None, fmt: str = ".3f") -> str:
            return f"{v:{fmt}}" if (v is not None and v == v) else "nan"

        def _blk(d: dict[str, Any], k: str) -> float:
            v = d.get(k)
            return float(v) if v is not None else float("nan")

        mean_mhz = _blk(rmse_blk, "mean") * 1e3
        std_mhz = _blk(rmse_blk, "std") * 1e3
        p95_mhz = _blk(rmse_blk, "p95") * 1e3
        lo_mhz = _blk(rmse_blk, "ci95_lo") * 1e3
        hi_mhz = _blk(rmse_blk, "ci95_hi") * 1e3
        cov = _blk(rmse_blk, "cov")
        tps = _blk(tps_blk, "mean")

        extra = []
        if dynamic:
            block = agg.get("DYN_RMSE_HZ", {})
            values = [_blk(block, k) * 1e3 for k in ("mean", "median", "max")]
            missing = all(v != v for v in values)
            extra = ["no value" if missing else "/".join(map(_f, values))]

        tbl.add_row(
            pair.scenario_entry,
            pair.method_id,
            f"{_f(mean_mhz)}±{_f(std_mhz)}",
            _f(p95_mhz),
            f"[{_f(lo_mhz)}, {_f(hi_mhz)}]",
            _f(cov, ".4f"),
            _f(tps),
            *extra,
        )
    console.print(tbl)
    for pair in result.pairs:
        if _has_tuning_problem(pair):
            note = ""
            if pair.tuning.status != "ok":
                note = f" - {pair.tuning.status}, pair not run"
            if pair.tuning.error:
                note += f": {pair.tuning.error.diagnostic}"
            console.print(
                f"[yellow]{pair.scenario_entry} x {pair.method_id}: "
                f"{pair.tuning.n_failed_trials}/{pair.tuning.n_candidates} "
                f"tuning trials failed{note}[/yellow]",
            )


def _print_late_tuning(result: SmokeResult, warm_up_s: float, fs_hz: float) -> None:
    """Say when "measured-support-v2" tuned on a later start than the metrics."""
    for pair in result.pairs:
        start = pair.tuning.warm_up_samples
        if start is not None and start > int(max(0.0, warm_up_s) * fs_hz):
            console.print(
                f"[yellow]{pair.scenario_entry} x {pair.method_id}: tuning scored "
                f"from sample {start}, later than metrics.warm_up_s = {warm_up_s:g}. "
                "The metrics can cover samples that tuning did not[/yellow]",
                soft_wrap=True,
                highlight=False,
            )


# ─────────────────────────────────────────────────────────────────────────────
# Plot generation
# ─────────────────────────────────────────────────────────────────────────────


def _generate_smoke_plots(
    cfg: BenchmarkConfig,
    result: SmokeResult,
    metric_cfg: MetricConfig,
    fig_dir: Path,
    ts: str,
) -> None:
    try:
        from openfreqbench.plotting.mc_summary import (
            plot_mc_distributions,
            plot_metric_heatmap,
        )
        from openfreqbench.plotting.suite_plots import (
            plot_benchmark_grid,
            plot_scenario_overview,
        )
        from openfreqbench.profiling.timing import TimingHarness
    except ImportError as exc:
        console.print(f"[yellow]Plot import error:[/yellow] {exc}")
        return

    harness = TimingHarness()
    scenario_data: list[dict[str, Any]] = []
    scenario_waveforms: dict[str, Any] = {}

    # Build reference waveforms (seed=0) for each scenario
    for scen_cfg, entry in zip(cfg.scenarios, scenario_entries(cfg.scenarios)):
        try:
            scen = ScenarioRegistry.build(scen_cfg.id, scen_cfg.params or None)
            if "seed" in scen.tuning_map:
                scen = scen.set_montecarlo_tuning({"seed": 0})
            wf = scen.build()
            scenario_waveforms[entry] = wf
            scenario_data.append(
                {
                    "id": entry,
                    "t": wf.t,
                    "v": wf.v,
                    "f_true": wf.f_true,
                    "fs_hz": wf.state.fs_hz,
                    "f_nom_hz": wf.state.f_nom_hz,
                    "schema": wf.state.schema,
                },
            )
        except Exception as exc:
            console.print(
                f"[yellow]Scenario build error ({scen_cfg.id}):[/yellow] {exc}",
            )

    # ── Scenario overview ──────────────────────────────────────────────────
    if scenario_data:
        try:
            p = plot_scenario_overview(
                scenario_data,
                fig_dir / "scenario_overview.png",
            )
            console.print(f"  [green]Figure:[/green] {p.name}")
        except Exception as exc:
            console.print(f"[yellow]Overview plot error:[/yellow] {exc}")

    # ── Benchmark grid ─────────────────────────────────────────────────────
    n_rows = len(result.scenarios)
    n_cols = len(result.estimators)
    grid_data: list[list[dict[str, Any] | None]] = [
        [None] * n_cols for _ in range(n_rows)
    ]

    for row, scen_id in enumerate(result.scenarios):
        for col, est_id in enumerate(result.estimators):
            pair = result.get_pair(scen_id, est_id)
            if pair is None or scen_id not in scenario_waveforms:
                continue
            if pair.tuning.status != "ok":
                continue
            wf = scenario_waveforms[scen_id]
            try:
                params = {**pair.estimator_policies, **pair.best_params}
                est_obj = EstimatorRegistry.build(est_id, params or None)
                with contextlib.suppress(Exception):
                    est_obj._fs_hint = wf.state.fs_hz
                v_in = estimator_voltage(est_obj, wf.v)
                f_hat_ref, _ = harness.timed_run(est_obj, v_in)
                f_hat_all = [tr.f_hat for tr in pair.traces]
                agg = pair.aggregated

                grid_data[row][col] = {
                    "t": wf.t,
                    "f_true": wf.f_true,
                    "f_hat_ref": f_hat_ref,
                    "f_hat_all": f_hat_all,
                    "latency": est_obj.latency_samples,
                    "rmse_mean": agg.get("RMSE_HZ", {}).get("mean", float("nan")),
                    "rmse_std": agg.get("RMSE_HZ", {}).get("std", float("nan")),
                    "p95_err": agg.get("RMSE_HZ", {}).get("p95", float("nan")),
                    "f_nom": wf.state.f_nom_hz,
                    "schema": wf.state.schema,
                }
            except Exception as exc:
                console.print(f"[yellow]Grid cell ({scen_id}x{est_id}):[/yellow] {exc}")

    try:
        p = plot_benchmark_grid(
            grid_data,
            result.scenarios,
            result.estimators,
            fig_dir / "benchmark_grid.png",
        )
        console.print(f"  [green]Figure:[/green] {p.name}")
    except Exception as exc:
        console.print(f"[yellow]Grid plot error:[/yellow] {exc}")

    # ── MC distribution violin plot ────────────────────────────────────────
    try:
        p = plot_mc_distributions(result, fig_dir / "mc_distributions.png")
        console.print(f"  [green]Figure:[/green] {p.name}")
    except Exception as exc:
        console.print(f"[yellow]MC distribution plot error:[/yellow] {exc}")

    # ── RMSE heatmap ──────────────────────────────────────────────────────
    try:
        p = plot_metric_heatmap(
            result,
            fig_dir / "metric_heatmap_rmse.png",
            metric="RMSE_HZ",
            stat="mean",
        )
        console.print(f"  [green]Figure:[/green] {p.name}")
    except Exception as exc:
        console.print(f"[yellow]Heatmap plot error:[/yellow] {exc}")
