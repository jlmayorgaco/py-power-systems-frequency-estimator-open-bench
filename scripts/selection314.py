"""Evidence for docs/next/SELECCION314.md: tuning under both selection policies.

``run OUT`` evaluates every candidate of the registered cases under legacy-v1 and
measured-support-v1 and writes the tables. ``--check OUT`` recomputes and compares
them, without the processor times. ``legacy OUT.json`` uses only what
``origin/main`` also has, so run it once per revision (PYTHONPATH) and compare the
files. ``recipe OUT.csv`` runs quick_smoke_3x3 under both policies. ``window``
prints which samples the reported RMSE_HZ covers on the event records. ``explain
DIR`` groups the rejected candidates of the saved tables and adds up the times.
``held`` compares validity and support with in-band-v1, where the hold rule can
count samples that the estimator withdrew.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
import csv
from functools import partial
import itertools
import json
import logging
import math
from pathlib import Path
import time
from typing import Any
import warnings

import numpy as np

from openfreqbench.core.config_models import load_config
from openfreqbench.core.registry import EstimatorRegistry, ScenarioRegistry
from openfreqbench.estimators.common.base import BaseEstimator, estimator_voltage
from openfreqbench.estimators.common.types import TuningParam
from openfreqbench.metrics.frequency import MetricConfig, compute_metrics
from openfreqbench.runners.smoke_benchmark import (
    SmokeBenchmarkRunner,
    TuningResult,
    _grid_search,
)
from openfreqbench.runners.trace_runner import TraceRunner

ROOT = Path(__file__).resolve().parents[1]
CASES = json.loads(
    (ROOT / "docs/next/protocols/selection314.json").read_text(encoding="utf-8"),
)["cases"]
NAMES = ("tone", "step", "long_tone")
WARM_UP = int(CASES["warm_up_s"] * CASES["fs_hz"])
CHUNK = 40
SUMMARY = "seleccion-314.csv"
REJECTED = "seleccion-314-descartes.csv"
TIMES = "seleccion-314-tiempos.csv"

Row = dict[str, Any]


def _methods(case: str) -> list[str]:
    listed = CASES[case].get("methods")
    return list(listed) if listed else EstimatorRegistry.list_names()


def _candidates(method: str) -> list[dict[str, Any]]:
    ranges = EstimatorRegistry.get(method).tuning_ranges()
    if not ranges:
        return []
    grids = [p.generate_grid() for p in ranges]
    return [dict(zip([p.name for p in ranges], v)) for v in itertools.product(*grids)]


def _build(case: str, method: str) -> tuple[Any, BaseEstimator]:
    params = CASES[case]["params"]
    return (
        ScenarioRegistry.build(CASES[case]["scenario"], params or None),
        EstimatorRegistry.build(method),
    )


def _search(case: str, method: str, params: Row, **policy: str) -> TuningResult:
    """Run the runner's own search on a grid that holds only ``params``."""
    scenario, estimator = _build(case, method)
    single = []
    for declared in estimator.tuning_ranges():
        value = params[declared.name]
        kind = declared.type
        single.append(TuningParam(declared.name, value, type=kind, values=[value]))
    estimator.tuning_ranges = lambda: single  # type: ignore[method-assign]
    return _grid_search(
        scenario=scenario,
        estimator=estimator,
        n_eval_seeds=1,
        seed_start=CASES["tuning_seeds"][0],
        cfg=MetricConfig(fs_hz=CASES["fs_hz"], warm_up_s=CASES["warm_up_s"]),
        perturb_specs={},
        **policy,  # type: ignore[arg-type]
    )


def _responds(case: str, method: str, params: Row) -> tuple[bool, float, int]:
    """Probe a candidate on every sample after warm-up, supported or not."""
    from openfreqbench.tuning import selection

    scenario, estimator = _build(case, method)
    estimator.set_params(**params)
    voltage = estimator_voltage(estimator, scenario.build().v)
    trace = selection.trace_support(estimator, voltage)
    whole = selection.SupportedTrace(trace.f_hat, np.ones(len(voltage), dtype=bool))
    try:
        selection.require_response(estimator, voltage, whole, WARM_UP)
    except selection.UnresponsiveCandidateError:
        return False, trace.coverage(WARM_UP), estimator.latency_samples
    return True, trace.coverage(WARM_UP), estimator.latency_samples


def _quiet() -> None:
    """Silence expected trial failures. Process-wide, so never from evaluate()."""
    logging.disable(logging.WARNING)
    warnings.filterwarnings("ignore", message="Py?.*GRU.*")
    warnings.filterwarnings("ignore", message="PyTorch.*")


def _evaluate(task: tuple[str, str, int], both: bool) -> list[Row]:
    case, method, first = task
    rows = []
    for index, params in enumerate(_candidates(method)[first : first + CHUNK], first):
        row: Row = {"case": case, "method": method, "index": index, "params": params}
        policies: dict[str, dict[str, str]] = {"legacy": {}}
        if both:
            policies["measured"] = {"selection_policy": "measured-support-v1"}
        for label, policy in policies.items():
            start = time.process_time()
            result = _search(case, method, params, **policy)
            row[f"{label}_cpu_s"] = time.process_time() - start
            row[f"{label}_score"] = result.best_score
            row[f"{label}_failure"] = [
                (f.stage, f.error_type, f.diagnostic) for f in result.failures
            ]
        if both and row["measured_failure"]:
            stage = row["measured_failure"][0][0]
            if stage in ("support", "probe"):
                answer = _responds(case, method, params)
                row["responds"], row["coverage"], row["latency"] = answer
        rows.append(row)
    return rows


def evaluate(names: list[str] | None, jobs: int, both: bool) -> list[Row]:
    tasks = [
        (case, method, first)
        for case in NAMES
        for method in _methods(case)
        if names is None or method in names
        for first in range(0, len(_candidates(method)), CHUNK)
    ]
    # Largest grids first, so the pool does not end with one long task.
    tasks.sort(key=lambda task: -len(_candidates(task[1])))
    work = partial(_evaluate, both=both)
    if jobs == 1:
        chunks: Iterator[list[Row]] = map(work, tasks)
        rows = [row for chunk in chunks for row in chunk]
    else:
        with ProcessPoolExecutor(jobs, initializer=_quiet) as pool:
            rows = [row for chunk in pool.map(work, tasks) for row in chunk]
    return sorted(
        rows,
        key=lambda r: (NAMES.index(r["case"]), r["method"], r["index"]),
    )


def _winner(rows: list[Row], label: str) -> Row | None:
    scored = [row for row in rows if not row[f"{label}_failure"]]
    return min(scored, key=lambda row: row[f"{label}_score"]) if scored else None


def _nominal_share(case: str, method: str, params: Row) -> float:
    """Fraction of run() after warm-up that is exactly the nominal frequency."""
    scenario, estimator = _build(case, method)
    estimator.set_params(**params)
    f_hat = estimator.run(estimator_voltage(estimator, scenario.build().v))
    return float(np.mean(f_hat[WARM_UP:] == 60.0))


def _reported(
    case: str,
    method: str,
    params: Row,
    *,
    historical_windows: bool = False,
) -> tuple[Any, Any]:
    """RMSE_HZ and DYN_RMSE_HZ of the trial that follows tuning."""
    scenario, estimator = _build(case, method)
    estimator.set_params(**params)
    metrics = TraceRunner(MetricConfig(fs_hz=CASES["fs_hz"])).run(scenario, estimator)
    steady = metrics.metrics["RMSE_HZ"]["value"]
    if not historical_windows:
        return steady, metrics.metrics["DYN_RMSE_HZ"]["value"]
    # Only the archived #314 table included startup in the dynamic window.
    # Reconstruct it directly from the trace, without changing the scorer.
    latency = max(0, int(metrics.latency_samples))
    n = min(len(metrics.f_hat), len(metrics.f_true))
    if n - latency <= WARM_UP + 2:
        return steady, None
    error = metrics.f_hat[latency:n] - metrics.f_true[: n - latency]
    selected = np.arange(len(error)) < WARM_UP
    if case == "step":
        # The pinned 1 s record steps at 0.5 s. Pre-roll is 250 ms.
        changes = np.flatnonzero(np.abs(metrics.f_true - metrics.f_true[0]) > 0.005)
        if (
            not changes.size
            or changes[0] != CASES["fs_hz"] // 2
            or len(metrics.f_true) != CASES["fs_hz"]
        ):
            raise ValueError("Unexpected selection-314 step")
        selected[int(0.25 * CASES["fs_hz"]) :] = True
    elif case not in ("tone", "long_tone"):
        raise ValueError("No historical window registered for this case")
    finite = error[selected & np.isfinite(error)]
    return steady, float(np.sqrt(np.mean(finite**2))) if finite.size else None


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.6g}"
    if isinstance(value, dict):
        return json.dumps(value)
    return str(value)


def tables(
    rows: list[Row],
    *,
    historical_windows: bool = False,
) -> dict[str, list[dict[str, str]]]:
    summary, times, rejected = [], [], []
    for (case, method), found in itertools.groupby(
        rows,
        key=lambda r: (r["case"], r["method"]),
    ):
        group = list(found)
        stages = [f[0] for r in group for f in r["measured_failure"]]
        line: Row = {
            "case": case,
            "method": method,
            "candidates": len(group),
            "legacy_failed": sum(bool(r["legacy_failure"]) for r in group),
            "failed_support": stages.count("support"),
            "failed_probe": stages.count("probe"),
            "failed_other": sum(s not in ("support", "probe") for s in stages),
        }
        winners = {label: _winner(group, label) for label in ("legacy", "measured")}
        for label, winner in winners.items():
            line[f"{label}_params"] = winner["params"] if winner else None
            line[f"{label}_score_hz"] = winner[f"{label}_score"] if winner else None
            line[f"{label}_nominal_share"] = (
                _nominal_share(case, method, winner["params"]) if winner else None
            )
            reported: tuple[Any, Any] = (None, None)
            if winner:
                reported = _reported(
                    case,
                    method,
                    winner["params"],
                    historical_windows=historical_windows,
                )
            line[f"{label}_rmse_hz"], line[f"{label}_dyn_rmse_hz"] = reported
        legacy, measured = winners["legacy"], winners["measured"]
        if measured is None:
            line["change"] = "no_result"
        elif legacy is None or legacy["index"] != measured["index"]:
            line["change"] = "params"
        else:
            line["change"] = "same"
        summary.append({k: _cell(v) for k, v in line.items()})
        cost = {k: sum(r[f"{k}_cpu_s"] for r in group) for k in winners}
        times.append(
            {
                "case": case,
                "method": method,
                "legacy_cpu_s": _cell(cost["legacy"]),
                "measured_cpu_s": _cell(cost["measured"]),
            },
        )
        for row in group:
            if "responds" in row:
                rejected.append(
                    {
                        "case": case,
                        "method": method,
                        "params": _cell(row["params"]),
                        "stage": row["measured_failure"][0][0],
                        "coverage": _cell(row["coverage"]),
                        "latency_samples": _cell(row["latency"]),
                        "responds": _cell(row["responds"]),
                        "legacy_score_hz": _cell(row["legacy_score"]),
                    },
                )
    return {SUMMARY: summary, REJECTED: rejected, TIMES: times}


def _write(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _same(a: str, b: str) -> bool:
    try:
        x, y = float(a), float(b)
    except ValueError:
        return a == b
    return math.isclose(x, y, rel_tol=1e-3, abs_tol=1e-6) or (x != x and y != y)


def check(folder: Path, new: dict[str, list[dict[str, str]]]) -> int:
    """Return the number of rows that differ from the saved tables."""
    different = 0
    for name in (SUMMARY, REJECTED):
        with (folder / name).open(encoding="utf-8") as stream:
            old = list(csv.DictReader(stream))
        methods = {(r["case"], r["method"]) for r in new[SUMMARY]}
        old = [r for r in old if (r["case"], r["method"]) in methods]
        different += abs(len(old) - len(new[name]))
        for a, b in zip(old, new[name]):
            if not all(_same(a[k], b[k]) for k in a):
                different += 1
                print(f"{name}: {a} != {b}")
    return different


def recipe(out: Path) -> None:
    """Both policies on the 3x3 recipe, with its 5 tuning seeds and 30 runs."""
    cfg = load_config(ROOT / "examples/quick_smoke_3x3.yaml")
    rows = []
    for policy in ("legacy-v1", "measured-support-v1"):
        result = SmokeBenchmarkRunner(
            n_runs=cfg.benchmark.n_runs,
            n_tune_eval=cfg.benchmark.n_tune_eval,
            seed_start=cfg.benchmark.seed_start,
            cfg=MetricConfig(fs_hz=cfg.metrics.fs_hz, warm_up_s=cfg.metrics.warm_up_s),
            selection_policy=policy,
        ).run(cfg.scenarios, cfg.estimators, ScenarioRegistry, EstimatorRegistry)
        for pair in result.pairs:
            tuning = pair.tuning
            stages = [f.stage for f in tuning.failures]
            rows.append(
                {
                    "policy": policy,
                    "scenario": pair.scenario_id,
                    "method": pair.method_id,
                    "status": tuning.status,
                    "params": _cell(
                        {k: tuning.best_params.get(k) for k in _grid(pair)},
                    ),
                    "tune_score_hz": _cell(tuning.best_score),
                    "coverage": _cell(tuning.best_coverage),
                    "failed_support": str(stages.count("support")),
                    "failed_probe": str(stages.count("probe")),
                    "candidates": str(tuning.n_candidates),
                    "rmse_hz": _cell(pair.aggregated.get("RMSE_HZ", {}).get("mean")),
                    "dyn_rmse_hz": _cell(
                        pair.aggregated.get("DYN_RMSE_HZ", {}).get("mean"),
                    ),
                },
            )
    _write(out, rows)


def window() -> None:
    """Recover the support of RMSE_HZ from unit errors placed on known samples."""
    cfg = load_config(ROOT / "examples/quick_smoke_3x3.yaml")
    records = [(s.id, s.params) for s in cfg.scenarios[1:]]
    for name, params in [("G2_E1_FreqStep", {}), *records]:
        scenario = ScenarioRegistry.build(name, params or None).build()
        truth = scenario.f_true
        event = int(np.flatnonzero(truth != truth[0])[0])
        after = np.arange(len(truth)) >= event
        single = np.arange(len(truth)) == WARM_UP
        shares = []
        for error in (after, single):
            metrics = compute_metrics(
                truth + error,
                truth,
                0.0,
                0,
                MetricConfig(fs_hz=CASES["fs_hz"]),
                roco_f_true=scenario.state.roco_f_true,
            )
            shares.append(metrics["RMSE_HZ"]["value"] ** 2)
        print(
            f"{name} {len(truth)} samples, event at {event}: RMSE_HZ covers "
            f"{1 / shares[1]:.0f} samples, {shares[0]:.0%} of them after the event",
        )


def held() -> None:
    """Valid fraction and support after warm-up, where they differ."""
    from openfreqbench.tuning.selection import trace_support

    records = (
        "G1_E1_1_Pure_60Hz",
        "G1_E1_Pure_50Hz",
        "G2_E7_Freq_Step_60_to_55",
        "IBR_Nightmare",
    )
    checked = 0
    for method in ("FFTPeak", "IpDFT", "RDFT", "WLS"):
        grids = {p.name: p for p in EstimatorRegistry.get(method).tuning_ranges()}
        windows = sorted({*grids["window_size"].generate_grid(), 64, 128})
        for name, window_size in itertools.product(records, windows):
            estimator = EstimatorRegistry.build(
                method,
                {"window_size": window_size, "validity_policy": "in-band-v1"},
            )
            record = ScenarioRegistry.build(name).build().v[:, 0]
            trace = trace_support(estimator, record)
            estimator.reset()
            valid = [
                estimator.update(float(v), i / CASES["fs_hz"]).is_valid
                for i, v in enumerate(record)
            ]
            share = float(np.mean(valid[WARM_UP:]))
            checked += 1
            if trace.coverage(WARM_UP) != share:
                print(
                    f"{method} {name} window {window_size}: valid {share:.3f}, "
                    f"support {trace.coverage(WARM_UP):.3f}",
                )
    print(f"{checked} combinations checked")


def explain(folder: Path) -> None:
    """Rejected candidates per method, and those that beat the new winner."""
    tables_in = []
    for name in (SUMMARY, REJECTED, TIMES):
        with (folder / name).open(encoding="utf-8") as stream:
            tables_in.append(list(csv.DictReader(stream)))
    summary, rejected, times = tables_in
    winner = {(r["case"], r["method"]): r["measured_score_hz"] for r in summary}
    key = ("case", "method", "stage", "responds")
    rejected.sort(key=lambda r: [r[k] for k in key])
    for group, found in itertools.groupby(rejected, lambda r: [r[k] for k in key]):
        rows = list(found)
        best = winner[group[0], group[1]]
        scores = [float(r["legacy_score_hz"]) for r in rows]
        latency = [int(r["latency_samples"]) for r in rows]
        coverage = [float(r["coverage"]) for r in rows]
        print(
            f"{' '.join(group)}: {len(rows)}, latency {min(latency)}-{max(latency)}, "
            f"coverage {min(coverage)}-{max(coverage)}, "
            f"legacy score {min(scores)}-{max(scores)}, "
            f"below the new winner {sum(s < float(best) for s in scores) if best else '-'}",
        )
    for case in NAMES:
        old, new = (
            sum(float(r[k]) for r in times if r["case"] == case)
            for k in ("legacy_cpu_s", "measured_cpu_s")
        )
        print(f"{case}: {old:.0f} s -> {new:.0f} s, ratio {new / old:.2f}")


def _grid(pair: Any) -> list[str]:
    return [p.name for p in EstimatorRegistry.get(pair.method_id).tuning_ranges()]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    run_parser = sub.add_parser("run")
    run_parser.add_argument("out", type=Path)
    run_parser.add_argument("--check", action="store_true")
    run_parser.add_argument(
        "--historical-windows",
        action="store_true",
        help="Reconstruct pre-332 dynamic RMSE only for the stored selection-314 tables.",
    )
    legacy_parser = sub.add_parser("legacy")
    legacy_parser.add_argument("out", type=Path)
    for item in (run_parser, legacy_parser):
        item.add_argument("--methods", nargs="+")
        item.add_argument("--jobs", type=int, default=1)
    sub.add_parser("recipe").add_argument("out", type=Path)
    sub.add_parser("window")
    sub.add_parser("held")
    sub.add_parser("explain").add_argument("folder", type=Path)
    args = parser.parse_args()
    _quiet()
    if args.mode == "explain":
        explain(args.folder)
        return
    if args.mode == "held":
        held()
        return
    if args.mode == "window":
        window()
        return
    if args.mode == "recipe":
        recipe(args.out)
        return
    if args.mode == "run" and args.historical_windows and not args.check:
        parser.error("--historical-windows requires --check")
    rows = evaluate(args.methods, args.jobs, both=args.mode == "run")
    if args.mode == "legacy":
        for row in rows:
            del row["legacy_cpu_s"]
            row["legacy_score"] = repr(row["legacy_score"])
        args.out.write_text(json.dumps(rows, indent=0), encoding="utf-8")
        print(f"{len(rows)} candidates")
        return
    new = tables(rows, historical_windows=args.historical_windows)
    if args.check:
        different = check(args.out, new)
        print(f"{different} rows differ")
        raise SystemExit(bool(different))
    for name, table in new.items():
        _write(args.out / name, table)


if __name__ == "__main__":
    main()
