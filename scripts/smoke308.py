"""Evidence for docs/next/SMOKE308.md: smoke results before and after #308.

``record OUT.json`` writes what the importable ``openfreqbench`` produces, so run
it once with PYTHONPATH on each revision. ``compare OLD.json NEW.json`` prints the
differences. ``fftpeak`` prints each FFTPeak window on a two-dimensional and on a
one-dimensional record. Wall-clock metrics are excluded from the comparison.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
from pathlib import Path
from typing import Any

import numpy as np

from openfreqbench.core.config_models import EstimatorCfg, ScenarioCfg
from openfreqbench.core.registry import EstimatorRegistry, ScenarioRegistry
from openfreqbench.metrics.frequency import MetricConfig
from openfreqbench.runners.smoke_benchmark import SmokeBenchmarkRunner
from openfreqbench.runners.trace_runner import TraceRunner

TONE = "G1_E1_1_Pure_60Hz"
THREE_PHASE = "UnbalancedSag"
TIMING = ("TIME", "CPU", "THROUGHPUT", "MEM")


def _digest(values: np.ndarray[Any, Any]) -> str:
    return hashlib.sha256(np.asarray(values, dtype=float).tobytes()).hexdigest()


def _is_timing(metric: str) -> bool:
    return any(word in metric for word in TIMING)


def _smoke(method: str) -> dict[str, Any]:
    """Full tuning grid on a 0.3 s nominal tone, one tuning seed, two runs."""
    runner = SmokeBenchmarkRunner(
        n_runs=2,
        n_tune_eval=1,
        cfg=MetricConfig(fs_hz=10_000.0, warm_up_s=0.05),
    )
    pair = runner.run(
        [ScenarioCfg(id=TONE, params={"T_s": 0.3})],
        [EstimatorCfg(id=method)],
        ScenarioRegistry,
        EstimatorRegistry,
    ).pairs[0]
    tuning = pair.tuning
    return {
        "status": tuning.status,
        "best_params": tuning.best_params,
        "best_score_hz": repr(float(tuning.best_score)),
        "n_candidates": tuning.n_candidates,
        "failed": sorted({f"{f.stage}:{f.error_type}" for f in tuning.failures}),
        "n_failed": len(tuning.failures),
        "traces": [_digest(t.f_hat) for t in pair.traces],
        "metrics": {
            name: repr(block.get("mean"))
            for name, block in pair.aggregated.items()
            if not _is_timing(name)
        },
    }


def _three_phase(method: str) -> str:
    """One default-configuration trace on a three-channel record."""
    try:
        trace = TraceRunner().run(
            ScenarioRegistry.build(THREE_PHASE),
            EstimatorRegistry.build(method),
            seed=0,
        )
    except Exception as exc:  # recorded in the output, not hidden
        return f"error:{type(exc).__name__}"
    return _digest(trace.f_hat)


def record(out: Path) -> None:
    result: dict[str, Any] = {}
    for method in EstimatorRegistry.list_names():
        try:
            tone: dict[str, Any] = _smoke(method)
        except Exception as exc:  # recorded in the output, not hidden
            tone = {"status": f"error:{type(exc).__name__}"}
        result[method] = {"tone": tone, "three_phase": _three_phase(method)}
        print(method, tone["status"], flush=True)
        out.write_text(json.dumps(result, indent=1, sort_keys=True), encoding="utf-8")


def compare(old_path: Path, new_path: Path) -> None:
    old = json.loads(old_path.read_text(encoding="utf-8"))
    new = json.loads(new_path.read_text(encoding="utf-8"))
    assert old.keys() == new.keys()
    for key in ("tone", "three_phase"):
        same = [m for m in old if old[m][key] == new[m][key]]
        print(f"{key}: identical for {len(same)} of {len(old)} methods")
        for method in sorted(set(old) - set(same)):
            a, b = old[method][key], new[method][key]
            if key == "three_phase":
                print(f"  {method}: {a[:22]} -> {b[:22]}")
                continue
            for label, row in (("old", a), ("new", b)):
                print(
                    f"  {method} {label}: {row['status']} "
                    f"params={row.get('best_params')} "
                    f"score={row.get('best_score_hz')} "
                    f"failed={row.get('n_failed')}/{row.get('n_candidates')} "
                    f"{row.get('failed')}",
                )


def fftpeak() -> None:
    """RMSE from 0.1 s on the first 0.4 s of the tone, per tuning window."""
    waveform = ScenarioRegistry.build(TONE).build()
    fs = float(waveform.state.fs_hz)
    matrix, truth = waveform.v[:4000], waveform.f_true[1000:4000]
    grid = EstimatorRegistry.get("FFTPeak").tuning_ranges()[0].generate_grid()
    print("window  bins[40,80)  (N,1) record            (N,) record")
    for size in grid:
        bins = np.fft.rfftfreq(size, 1.0 / fs)
        cells = []
        for record_in in (matrix, matrix[:, 0]):
            estimator = EstimatorRegistry.build(
                "FFTPeak",
                {"fs": fs, "window_size": size},
            )
            try:
                estimate = estimator.run(record_in)
            except TypeError as exc:
                cells.append(type(exc).__name__)
                continue
            error = estimate[1000:] - truth
            rmse = float(np.sqrt(np.mean(error**2)))
            cells.append(f"rmse={rmse:.6f} const60={bool(np.all(estimate == 60))}")
        count = int(((bins >= 40) & (bins < 80)).sum())
        print(f"{size:6d}  {count:11d}  {cells[0]:22s}  {cells[1]}")


def changed() -> None:
    """The six affected methods on the default record of the nominal tone."""
    for method in ("DynamicPhasor", "Goertzel", "IpDFT", "TFT", "WLS", "FFTPeak"):
        pair = (
            SmokeBenchmarkRunner(n_runs=1, n_tune_eval=1)
            .run(
                [ScenarioCfg(id=TONE)],
                [EstimatorCfg(id=method)],
                ScenarioRegistry,
                EstimatorRegistry,
            )
            .pairs[0]
        )
        tuning = pair.tuning
        line = f"{method}: {tuning.status} failed={tuning.n_failed_trials}"
        line += f"/{tuning.n_candidates}"
        if pair.traces:
            constant = bool(np.all(pair.traces[0].f_hat[1000:] == 60))
            line += f" params={tuning.best_params} score={tuning.best_score:.6g}"
            line += f" constant_60_after_0.1s={constant}"
        print(line)


def three_phase() -> None:
    """What each method returns for the three-channel record."""
    for method in EstimatorRegistry.list_names():
        try:
            trace = TraceRunner().run(
                ScenarioRegistry.build(THREE_PHASE),
                EstimatorRegistry.build(method),
                seed=0,
            )
        except Exception as exc:  # printed, not hidden
            print(f"{method}: {type(exc).__name__}")
            continue
        finite = trace.f_hat[np.isfinite(trace.f_hat)]
        if not finite.size:
            print(f"{method}: all NaN")
        elif np.ptp(finite) == 0:
            print(f"{method}: constant {finite[0]:g}")
        else:
            print(f"{method}: varies")


def sag() -> None:
    """Default configurations on UnbalancedSag, seed 42. Phase a has no sag."""
    for method in ("TFT", "LKF", "Prony"):
        trace = TraceRunner().run(
            ScenarioRegistry.build(THREE_PHASE),
            EstimatorRegistry.build(method),
            seed=42,
        )
        print(f"{method}: RMSE_HZ={trace.metrics['RMSE_HZ']['value']:.6g}")


def stored_tft() -> None:
    """Stored results/q1_suite TFT reports against one rerun with their parameters."""
    root = Path(__file__).resolve().parents[1] / "results" / "q1_suite"
    renamed = {"G1_E1_Pure_60Hz": TONE}
    for path in sorted(root.glob("*/TFT/*_report.json")):
        stored = json.loads(path.read_text(encoding="utf-8"))
        scenario = stored["scenario_id"]
        params = dict(stored["method_params"])
        line = f"{scenario}: stored RMSE_HZ={stored['aggregated']['RMSE_HZ']['mean']:g}"
        try:
            trace = TraceRunner().run(
                ScenarioRegistry.build(renamed.get(scenario, scenario)),
                EstimatorRegistry.build("TFT", params),
                seed=stored["seed_start"],
            )
        except TypeError as exc:
            print(f"{line} rerun={type(exc).__name__}")
            continue
        print(f"{line} rerun RMSE_HZ={trace.metrics['RMSE_HZ']['value']:.6g}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("record").add_argument("out", type=Path)
    cmp_parser = sub.add_parser("compare")
    cmp_parser.add_argument("old", type=Path)
    cmp_parser.add_argument("new", type=Path)
    sub.add_parser("fftpeak")
    sub.add_parser("changed")
    sub.add_parser("three-phase")
    sub.add_parser("sag")
    sub.add_parser("stored-tft")
    args = parser.parse_args()
    logging.disable(logging.WARNING)
    if args.mode == "record":
        record(args.out)
    elif args.mode == "compare":
        compare(args.old, args.new)
    else:
        modes = {"fftpeak": fftpeak, "changed": changed, "three-phase": three_phase}
        modes.update({"sag": sag, "stored-tft": stored_tft})
        modes[args.mode]()


if __name__ == "__main__":
    main()
