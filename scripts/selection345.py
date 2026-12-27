"""Evidence for docs/next/SELECCION345.md: tuning under measured-support-v2.

``run DIR`` evaluates every candidate of the registered cases under v2, compares
the winners with the frozen #314 table and searches the cause of each change.
``--check`` recomputes and compares, without the processor times. ``identity
OUT.json`` uses only what ``origin/main`` also has: run it once per revision with
PYTHONPATH and compare the files with ``same MAIN BRANCH OUT.csv``. ``recipe OUT.csv`` runs
quick_smoke_3x3 under the three policies. ``held OUT.csv`` repeats the 92
combinations of #314 with both hold rules. ``summary DIR`` prints the figures
quoted in the note. ``run`` with ``--methods`` and ``merge OUT DIR...`` split a
long study into groups of methods.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
import hashlib
import itertools
import json
import os
from pathlib import Path
import time
from typing import Any

if __name__ == "__main__":
    # Before numpy loads. The last bits of TFT depend on the number of threads.
    # Worker processes inherit these values.
    for _name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[_name] = "1"

import numpy as np
from scripts.selection314 import (
    CHUNK,
    SUMMARY,
    Row,
    _candidates,
    _cell,
    _grid,
    _quiet,
    _same,
    _write,
)

from openfreqbench.core.config_models import load_config
from openfreqbench.core.registry import EstimatorRegistry, ScenarioRegistry
from openfreqbench.estimators.common.base import estimator_voltage
from openfreqbench.estimators.common.types import TuningParam
from openfreqbench.metrics.frequency import MetricConfig
from openfreqbench.runners.smoke_benchmark import SmokeBenchmarkRunner, _grid_search
from openfreqbench.runners.trace_runner import TraceRunner

ROOT = Path(__file__).resolve().parents[1]
CASES = json.loads(
    (ROOT / "docs/next/protocols/selection345.json").read_text(encoding="utf-8"),
)["cases"]
FROZEN = ROOT / "docs/next/evidencia" / SUMMARY
NAMES = ("tone", "step", "long_tone")
FS = CASES["fs_hz"]
WARM_UP = int(CASES["warm_up_s"] * FS)
V1, V2 = "measured-support-v1", "measured-support-v2"
WINNERS = "ganadores.csv"
FAILED = "descartes.csv"
CAUSES = "causas.csv"
TIMES = "tiempos.csv"

Task = tuple[str, str, int, str, float]


def _search(
    case: str,
    method: str,
    params: Row,
    policy: str,
    warm_up_s: float,
) -> Any:
    """Run the runner's own search on a grid that holds only ``params``."""
    record = CASES[case]
    estimator = EstimatorRegistry.build(method)
    single = [
        TuningParam(p.name, params[p.name], type=p.type, values=[params[p.name]])
        for p in estimator.tuning_ranges()
    ]
    estimator.tuning_ranges = lambda: single  # type: ignore[method-assign]
    return _grid_search(
        scenario=ScenarioRegistry.build(record["scenario"], record["params"] or None),
        estimator=estimator,
        n_eval_seeds=1,
        seed_start=CASES["tuning_seeds"][0],
        cfg=MetricConfig(fs_hz=FS, warm_up_s=warm_up_s),
        perturb_specs={},
        selection_policy=policy,
    )


def shared_warm_up(method: str) -> int:
    """Warm-up of the whole grid. A grid split into single candidates needs it."""
    from openfreqbench.tuning.selection import longest_window

    estimator = EstimatorRegistry.build(method)
    longest = longest_window(estimator, _candidates(method), lambda: None)
    return max(WARM_UP, longest)


def _seconds(samples: int) -> float:
    """Return a time that the runner truncates to exactly ``samples``."""
    return (samples + 0.5) / FS


def _evaluate(task: Task) -> list[Row]:
    case, method, first, policy, warm_up_s = task
    rows = []
    for index, params in enumerate(_candidates(method)[first : first + CHUNK], first):
        start = time.process_time()
        result = _search(case, method, params, policy, warm_up_s)
        rows.append(
            {
                "case": case,
                "method": method,
                "policy": policy,
                "index": index,
                "params": params,
                "score": result.best_score,
                "warm_up": getattr(result, "warm_up_samples", None),
                "status": result.status,
                "failure": [
                    (f.stage, f.error_type, f.diagnostic) for f in result.failures
                ],
                "cpu_s": time.process_time() - start,
            },
        )
    return rows


def evaluate(pairs: list[tuple[str, str, str, float]], jobs: int) -> list[Row]:
    """Evaluate every candidate of each (case, method, policy, warm-up)."""
    tasks: list[Task] = [
        (case, method, first, policy, warm_up_s)
        for case, method, policy, warm_up_s in pairs
        for first in range(0, len(_candidates(method)), CHUNK)
    ]
    tasks.sort(key=lambda task: -len(_candidates(task[1])))
    if jobs == 1:
        rows = [row for task in tasks for row in _evaluate(task)]
    else:
        with ProcessPoolExecutor(jobs, initializer=_quiet) as pool:
            rows = [row for chunk in pool.map(_evaluate, tasks) for row in chunk]
    return sorted(rows, key=lambda r: (r["case"], r["method"], r["policy"], r["index"]))


def winner(rows: list[Row]) -> Row | None:
    """First best score in grid order, as in the runner."""
    scored = [row for row in rows if row["status"] == "ok"]
    return min(scored, key=lambda row: row["score"]) if scored else None


def _trial(case: str, method: str, params: Row, start: int) -> Row:
    """Metrics of the trial after tuning, and run() from ``start`` to the end."""
    record = CASES[case]
    scenario = ScenarioRegistry.build(record["scenario"], record["params"] or None)
    estimator = EstimatorRegistry.build(method)
    estimator.set_params(**params)
    metrics = TraceRunner(MetricConfig(fs_hz=FS)).run(scenario, estimator).metrics
    waveform = scenario.build()
    f_hat = estimator.run(estimator_voltage(estimator, waveform.v))
    error = np.abs(f_hat - waveform.f_true)[start:]
    return {
        "rmse_hz": metrics["RMSE_HZ"]["value"],
        "dyn_rmse_hz": metrics["DYN_RMSE_HZ"]["value"],
        "common_rmse_hz": float(np.sqrt(np.mean(error**2))),
        "common_median_hz": float(np.median(error)),
        "common_max_hz": float(np.max(error)),
    }


def _frozen() -> dict[tuple[str, str], dict[str, str]]:
    with FROZEN.open(encoding="utf-8") as stream:
        return {(r["case"], r["method"]): r for r in csv.DictReader(stream)}


def _pre_event(case: str) -> int:
    """Samples before the first change of the reference; 0 without an event."""
    record = CASES[case]
    truth = (
        ScenarioRegistry.build(record["scenario"], record["params"] or None)
        .build()
        .f_true
    )
    return int(np.argmax(truth != truth[0]))


def _grouped(rows: list[Row]) -> dict[tuple[str, str], list[Row]]:
    groups: dict[tuple[str, str], list[Row]] = {}
    for row in rows:
        groups.setdefault((row["case"], row["method"]), []).append(row)
    return groups


def study(names: list[str] | None, jobs: int) -> dict[str, list[dict[str, str]]]:
    selected = [
        (case, method)
        for case in NAMES
        for method in sorted(
            CASES[case].get("methods") or EstimatorRegistry.list_names(),
        )
        if _candidates(method) and (names is None or method in names)
    ]
    starts = {method: shared_warm_up(method) for _, method in selected}
    found = _grouped(
        evaluate([(c, m, V2, _seconds(starts[m])) for c, m in selected], jobs),
    )
    frozen = _frozen()
    # The PI_GRU grid changed on main after #314, so its old rows are recomputed.
    redo = [(c, m) for c, m in selected if m == "PI_GRU"]
    base = CASES["warm_up_s"]
    redone = {
        policy: _grouped(evaluate([(c, m, policy, base) for c, m in redo], jobs))
        for policy in ("legacy-v1", V1)
    }
    chosen: dict[tuple[str, str], dict[str, Row | None]] = {}
    for key in selected:
        old: dict[str, Row | None] = {}
        for label, policy in (("legacy", "legacy-v1"), ("v1", V1)):
            if key in redone[policy]:
                best = winner(redone[policy][key])
                old[label] = best["params"] if best else None
            else:
                column = "legacy_params" if label == "legacy" else "measured_params"
                text = frozen[key][column]
                old[label] = json.loads(text) if text else None
        best = winner(found[key])
        chosen[key] = {**old, "v2": best["params"] if best else None}

    changed = [key for key in selected if chosen[key]["v1"] != chosen[key]["v2"]]
    alternative = _grouped(
        evaluate([(c, m, V1, _seconds(starts[m])) for c, m in changed], jobs),
    )
    winners, failed, causes, times = [], [], [], []
    for key in selected:
        case, method = key
        start, group = starts[method], found[key]
        event = _pre_event(case)
        length = len(
            ScenarioRegistry.build(
                CASES[case]["scenario"],
                CASES[case]["params"] or None,
            )
            .build()
            .f_true,
        )
        stages = [f[0] for r in group for f in r["failure"]]
        best = winner(group)
        line: Row = {
            "case": case,
            "method": method,
            "candidates": len(group),
            "warm_up_samples": start,
            "unscored_share": start / length,
            "unscored_pre_event_share": min(1.0, start / event) if event else None,
            "failed_support": stages.count("support"),
            "failed_probe": stages.count("probe"),
            "failed_other": sum(s not in ("support", "probe") for s in stages),
            "v2_score_hz": best["score"] if best else None,
            "v1_to_v2": "changed" if key in changed else "same",
            "legacy_to_v2": (
                "same" if chosen[key]["legacy"] == chosen[key]["v2"] else "changed"
            ),
        }
        for label, params in chosen[key].items():
            line[f"{label}_params"] = params
            trial = _trial(case, method, params, start) if params else {}
            for name in (
                "rmse_hz",
                "dyn_rmse_hz",
                "common_rmse_hz",
                "common_median_hz",
                "common_max_hz",
            ):
                line[f"{label}_{name}"] = trial.get(name)
        winners.append(line)
        failed += [
            {
                "case": case,
                "method": method,
                "params": row["params"],
                "stage": row["failure"][0][0],
                "error": row["failure"][0][1],
                "message": row["failure"][0][2],
            }
            for row in group
            if row["failure"]
        ]
        if key in changed:
            other = winner(alternative[key])
            same = (other is None and best is None) or (
                other is not None
                and best is not None
                and other["index"] == best["index"]
                and other["score"] == best["score"]
            )
            differ = sum(
                (a["status"], a["score"]) != (b["status"], b["score"])
                for a, b in zip(alternative[key], group)
                if a["status"] == "ok" or b["status"] == "ok"
            )
            causes.append(
                {
                    "case": case,
                    "method": method,
                    "v1_long_warm_up_params": other["params"] if other else None,
                    "v1_long_warm_up_score_hz": other["score"] if other else None,
                    "same_as_v2": same,
                    "candidates_that_differ": differ,
                },
            )
        times.append(
            {"case": case, "method": method, "cpu_s": sum(r["cpu_s"] for r in group)},
        )
    tables = {WINNERS: winners, FAILED: failed, CAUSES: causes, TIMES: times}
    return {
        name: [{k: _cell(v) for k, v in row.items()} for row in rows]
        for name, rows in tables.items()
    }


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def check(folder: Path, new: dict[str, list[dict[str, str]]]) -> int:
    """Return the number of rows that differ from the saved tables."""
    methods = {(r["case"], r["method"]) for r in new[WINNERS]}
    different = 0
    for name in (WINNERS, FAILED, CAUSES):
        old = [r for r in _read(folder / name) if (r["case"], r["method"]) in methods]
        different += abs(len(old) - len(new[name]))
        for a, b in zip(old, new[name]):
            # The wording of the rejections changed after the run, in the review.
            if not all(_same(a[k], b[k]) for k in a if k != "message"):
                different += 1
                print(f"{name}: {a} != {b}")
    return different


def merge(out: Path, folders: list[Path]) -> None:
    """Join tables of disjoint method groups in case and method order."""
    for name in (WINNERS, FAILED, CAUSES, TIMES):
        rows = [
            row
            for folder in folders
            if (folder / name).exists()
            for row in _read(folder / name)
        ]
        # Stable, so the candidates of a pair keep the order of the grid.
        rows.sort(key=lambda r: (NAMES.index(r["case"]), r["method"]))
        if name == WINNERS:
            pairs = [(r["case"], r["method"]) for r in rows]
            if len(set(pairs)) != len(pairs):
                raise ValueError("A method appears in more than one folder")
        _write(out / name, rows)


def identity(names: list[str] | None, jobs: int) -> list[Row]:
    """Both earlier policies for every candidate, with the score bits."""
    methods = [m for m in EstimatorRegistry.list_names() if names is None or m in names]
    base = CASES["warm_up_s"]
    pairs = [("identity", m, p, base) for m in methods for p in ("legacy-v1", V1)]
    rows = evaluate(pairs, jobs)
    for row in rows:
        del row["cpu_s"], row["warm_up"]
        row["score"] = float(row["score"]).hex()
    return rows


def _digests(main: list[Row], branch: list[Row]) -> list[dict[str, str]]:
    """Return one line per method and policy with the digest of every result."""
    lines = []
    for method, policy in sorted({(r["method"], r["policy"]) for r in main}):
        parts = [
            [r for r in rows if (r["method"], r["policy"]) == (method, policy)]
            for rows in (main, branch)
        ]
        old, new = (
            hashlib.sha256(json.dumps(part, sort_keys=True).encode()).hexdigest()
            for part in parts
        )
        lines.append(
            {
                "method": method,
                "policy": policy,
                "candidates": str(len(parts[0])),
                "failed": str(sum(bool(r["failure"]) for r in parts[0])),
                "sha256_main": old,
                "sha256_branch": new,
            },
        )
    return lines


def recipe() -> list[dict[str, str]]:
    cfg = load_config(ROOT / "examples/quick_smoke_3x3.yaml")
    rows = []
    for policy in ("legacy-v1", V1, V2):
        result = SmokeBenchmarkRunner(
            n_runs=cfg.benchmark.n_runs,
            n_tune_eval=cfg.benchmark.n_tune_eval,
            seed_start=cfg.benchmark.seed_start,
            cfg=MetricConfig(fs_hz=cfg.metrics.fs_hz, warm_up_s=cfg.metrics.warm_up_s),
            selection_policy=policy,
        ).run(cfg.scenarios, cfg.estimators, ScenarioRegistry, EstimatorRegistry)
        for pair in result.pairs:
            row: Row = {
                "policy": policy,
                "scenario": pair.scenario_id,
                "method": pair.method_id,
                "status": pair.tuning.status,
                "params": {k: pair.best_params.get(k) for k in _grid(pair)},
                "failed": pair.tuning.n_failed_trials,
                "warm_up_samples": pair.tuning.warm_up_samples,
            }
            for metric in ("RMSE_HZ", "DYN_RMSE_HZ"):
                block = pair.aggregated.get(metric, {})
                for stat in ("mean", "median", "max"):
                    row[f"{metric.lower()}_{stat}"] = block.get(stat)
            rows.append({k: _cell(v) for k, v in row.items()})
    return rows


def held() -> list[dict[str, str]]:
    from openfreqbench.tuning.selection import MAXIMUM_HOLD_S, trace_support

    records = (
        "G1_E1_1_Pure_60Hz",
        "G1_E1_Pure_50Hz",
        "G2_E7_Freq_Step_60_to_55",
        "IBR_Nightmare",
    )
    rows = []
    for method in ("FFTPeak", "IpDFT", "RDFT", "WLS"):
        grids = {p.name: p for p in EstimatorRegistry.get(method).tuning_ranges()}
        windows = sorted({*grids["window_size"].generate_grid(), 64, 128})
        for name, size in itertools.product(records, windows):
            estimator = EstimatorRegistry.build(
                method,
                {"window_size": size, "validity_policy": "in-band-v1"},
            )
            record = ScenarioRegistry.build(name).build().v[:, 0]
            v1 = trace_support(estimator, record)
            v2 = trace_support(estimator, record, round(MAXIMUM_HOLD_S * FS))
            estimator.reset()
            valid = np.array(
                [
                    estimator.update(float(v), i / FS).is_valid
                    for i, v in enumerate(record)
                ],
            )
            # Longest run of withdrawn samples between two valid ones.
            gaps = np.diff(np.flatnonzero(valid)) - 1
            rows.append(
                {
                    "method": method,
                    "scenario": name,
                    "window_size": str(size),
                    "valid": _cell(float(np.mean(valid[WARM_UP:]))),
                    "support_v1": _cell(v1.coverage(WARM_UP)),
                    "support_v2": _cell(v2.coverage(WARM_UP)),
                    "longest_gap_samples": _cell(int(gaps.max()) if gaps.size else -1),
                },
            )
    return rows


def _stats(values: list[float]) -> str:
    if not values:
        return "no values"
    a = np.array(values)
    return (
        f"n {len(a)}, mean {a.mean():+.4g}, median {np.median(a):+.4g}, "
        f"min {a.min():+.4g}, max {a.max():+.4g}, worse {int((a > 0).sum())}"
    )


def summary(folder: Path) -> None:
    rows = _read(folder / WINNERS)
    for case in NAMES:
        group = [r for r in rows if r["case"] == case]
        print(f"## {case}: {len(group)} methods")
        for old in ("v1", "legacy"):
            moved = [r for r in group if r[f"{old}_to_v2"] == "changed"]
            print(f"{old} -> v2: {len(moved)} changed")
            # rmse_hz was not in the registered summary. It was added after the run.
            for metric in ("rmse_hz", "dyn_rmse_hz", "common_rmse_hz"):
                change = [
                    float(r[f"v2_{metric}"]) - float(r[f"{old}_{metric}"])
                    for r in moved
                    if r[f"v2_{metric}"] and r[f"{old}_{metric}"]
                ]
                print(f"  change in {metric}: {_stats(change)}")
            for r in moved:
                print(
                    f"  {r['method']} (from {r['warm_up_samples']}): "
                    f"{r[f'{old}_params']} -> {r['v2_params']}",
                )
                for metric in (
                    "rmse_hz",
                    "dyn_rmse_hz",
                    "common_rmse_hz",
                    "common_median_hz",
                    "common_max_hz",
                ):
                    print(
                        f"    {metric}: {r[f'{old}_{metric}']} -> {r[f'v2_{metric}']}",
                    )
        share = [float(r["unscored_share"]) for r in group]
        print(f"unscored share: median {np.median(share):.3f}, max {max(share):.3f}")
    print("## failed candidates")
    for (case, method, stage), found in itertools.groupby(
        _read(folder / FAILED),
        key=lambda r: (r["case"], r["method"], r["stage"]),
    ):
        print(f"{case} {method} {stage}: {len(list(found))}")
    print("## causes")
    for r in _read(folder / CAUSES):
        print(r["case"], r["method"], r["same_as_v2"], r["candidates_that_differ"])
    times = _read(folder / TIMES)
    for case in NAMES:
        total = sum(float(r["cpu_s"]) for r in times if r["case"] == case)
        print(f"{case}: {total:.0f} s of processor time")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    run_parser = sub.add_parser("run")
    run_parser.add_argument("--check", action="store_true")
    identity_parser = sub.add_parser("identity")
    for item in (run_parser, identity_parser):
        item.add_argument("out", type=Path)
        item.add_argument("--methods", nargs="+")
        item.add_argument("--jobs", type=int, default=1)
    for name in ("recipe", "held", "summary"):
        sub.add_parser(name).add_argument("out", type=Path)
    merge_parser = sub.add_parser("merge")
    merge_parser.add_argument("out", type=Path)
    merge_parser.add_argument("folders", type=Path, nargs="+")
    same_parser = sub.add_parser("same")
    same_parser.add_argument("files", type=Path, nargs=2)
    same_parser.add_argument("out", type=Path)
    args = parser.parse_args()
    _quiet()
    if args.mode == "identity":
        rows = identity(args.methods, args.jobs)
        args.out.write_text(json.dumps(rows, indent=0), encoding="utf-8")
        print(f"{len(rows)} results, {len({r['method'] for r in rows})} methods")
    elif args.mode == "same":
        a, b = (json.loads(path.read_text(encoding="utf-8")) for path in args.files)
        different = abs(len(a) - len(b)) + sum(x != y for x, y in zip(a, b))
        print(f"{len(a)} and {len(b)} results, {different} differ")
        _write(args.out, _digests(a, b))
        raise SystemExit(bool(different))
    elif args.mode == "run":
        tables = study(args.methods, args.jobs)
        if args.check:
            different = check(args.out, tables)
            print(f"{different} rows differ")
            raise SystemExit(bool(different))
        for name, rows in tables.items():
            if rows:
                _write(args.out / name, rows)
    elif args.mode == "merge":
        merge(args.out, args.folders)
    elif args.mode == "summary":
        summary(args.out)
    else:
        _write(args.out, recipe() if args.mode == "recipe" else held())


if __name__ == "__main__":
    main()
