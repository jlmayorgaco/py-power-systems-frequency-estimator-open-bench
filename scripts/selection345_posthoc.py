"""Post hoc analyses for docs/next/SELECCION345.md, asked for in its review.

None of this was registered. ``run DIR`` writes four tables: ``frecuencia.csv``
(Goertzel at several sampling rates), ``retencion-corta.csv`` (test estimators
that repeat one value on short records, or refresh it late), ``ventanas.csv``
(samples used by RMSE_HZ against samples scored by tuning) and
``calentamiento.csv`` (the RLS winner with a larger ``metrics.warm_up_s``).
``--check`` recomputes and compares them.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

import numpy as np
from scripts.selection314 import _cell, _quiet, _same, _write

from openfreqbench.core.registry import EstimatorRegistry, ScenarioRegistry
from openfreqbench.estimators.common.base import BaseEstimator
from openfreqbench.estimators.common.types import (
    EstimatorOutput,
    EstimatorSpec,
    TuningParam,
    TuningSpec,
)
from openfreqbench.metrics.frequency import MetricConfig, compute_metrics
from openfreqbench.runners.smoke_benchmark import TuningResult, _grid_search
from openfreqbench.runners.trace_runner import TraceRunner

ROOT = Path(__file__).resolve().parents[1]
SAVED = ROOT / "docs/next/evidencia/selection345/ganadores.csv"
TONE, STEP = "G1_E1_1_Pure_60Hz", "G2_E1_FreqStep"
V1, V2 = "measured-support-v1", "measured-support-v2"


class Repeater(BaseEstimator):
    """Measure once and repeat the value, valid once every ``period`` samples.

    ``period`` 0 never declares it valid again, and -1 keeps measuring. The
    measurement is the time between rising crossings, rounded to 1 mHz, taken
    at the first estimate from sample ``start`` on. It is not a real method.
    """

    SPEC = EstimatorSpec(
        name="Repeater",
        family="test",
        family_path="test",
        complexity="O(1)",
        latency_type="causal",
    )

    @classmethod
    def default_config(cls) -> dict[str, Any]:
        return {"fs": 10_000.0, "period": -1, "start": 0, "declared": 0}

    def structural_latency_samples(self) -> int:
        return int(self._config["declared"])

    def reset(self) -> None:
        self._previous = 0.0
        self._index = self._since = 0
        self._crossing: float | None = None
        self._hz: float | None = None
        self._kept: float | None = None

    def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput:
        self._index += 1
        if self._previous < 0.0 <= voltage:
            crossing = self._index - voltage / (voltage - self._previous)
            if self._crossing is not None:
                self._hz = self._config["fs"] / (crossing - self._crossing)
            self._crossing = crossing
        self._previous = voltage
        if self._hz is None:
            return EstimatorOutput(60.0, valid=False)
        period = self._config["period"]
        if period < 0:
            return EstimatorOutput(self._hz, valid=True)
        if self._kept is None:
            if self._index < self._config["start"]:
                return EstimatorOutput(self._hz, valid=False)
            self._kept = round(self._hz, 3)
            return EstimatorOutput(self._kept, valid=True)
        self._since += 1
        again = period > 0 and self._since % period == 0
        return EstimatorOutput(self._kept, valid=again)


def search(
    estimator: BaseEstimator,
    policy: str,
    seconds: float,
    fs_hz: int = 10_000,
    warm_up_s: float = 0.1,
) -> TuningResult:
    return _grid_search(
        scenario=ScenarioRegistry.build(TONE, {"T_s": seconds, "fs_hz": fs_hz}),
        estimator=estimator,
        n_eval_seeds=1,
        seed_start=0,
        cfg=MetricConfig(fs_hz=fs_hz, warm_up_s=warm_up_s),
        perturb_specs={},
        selection_policy=policy,
    )


def repeater(period: int, fs_hz: int = 10_000, **config: Any) -> BaseEstimator:
    """Grid of two: the repeater first, then the same estimator measuring."""
    spec = TuningSpec(
        params=[
            TuningParam("period", period, type="categorical", values=[period, -1]),
        ],
    )
    cls = type(
        "_Repeater",
        (Repeater,),
        {"tuning_spec": classmethod(lambda cls: spec)},
    )
    return cls({"fs": float(fs_hz), **config})


def rates() -> list[dict[str, Any]]:
    """Goertzel on a 3 s tone. The long warm-up isolates the hold limit."""
    rows = []
    for fs_hz in (10_000, 8_200, 8_000, 7_800, 7_700, 7_500, 5_000, 4_000):
        for policy, warm_up_s in ((V1, 2047.5 / fs_hz), (V2, 0.1)):
            estimator = EstimatorRegistry.build("Goertzel", {"fs": float(fs_hz)})
            result = search(estimator, policy, 3.0, fs_hz, warm_up_s)
            scenario = ScenarioRegistry.build(TONE, {"T_s": 3.0, "fs_hz": fs_hz})
            metrics = TraceRunner(MetricConfig(fs_hz=fs_hz)).run(scenario, estimator)
            rows.append(
                {
                    "fs_hz": fs_hz,
                    "policy": policy,
                    "warm_up_samples": (
                        int(max(warm_up_s * fs_hz, 0.1 * fs_hz))
                        if policy == V1
                        else result.warm_up_samples
                    ),
                    "window_size": result.best_params["window_size"],
                    "score_hz": result.best_score,
                    "rmse_hz": metrics.metrics["RMSE_HZ"]["value"],
                    "rejected": [f.parameters["window_size"] for f in result.failures],
                },
            )
    return rows


def short_holds() -> list[dict[str, Any]]:
    rows = []
    frozen = [(0, t, 0, 0) for t in (0.2, 0.25, 0.28, 0.3, 0.5)]
    frozen += [(0, t, 400, 0) for t in (0.3, 0.5)]
    frozen += [(0, t, 4000, 4095) for t in (0.51, 0.6, 0.65, 0.7)]
    late = [(n, 2.0, 0, 0) for n in (2400, 2500, 2501, 2600, 2630, 2640, 2700)]
    for period, seconds, start, declared in frozen + late:
        estimator = repeater(period, start=start, declared=declared)
        result = search(estimator, V2, seconds)
        rows.append(
            {
                "period_samples": period,
                "record_s": seconds,
                "measured_from": start,
                "warm_up_samples": result.warm_up_samples,
                "repeater_wins": result.best_params == {"period": period},
                "message": result.failures[0].diagnostic if result.failures else "",
            },
        )
    return rows


def _steady_outputs(waveform: Any, latency: int, warm_up_s: float) -> tuple[int, int]:
    """Output samples that enter RMSE_HZ, found by placing errors on them."""
    truth = waveform.f_true

    def counted(first: int, last: int) -> bool:
        error = np.zeros(len(truth))
        error[first:last] = 1.0
        # The metric compares output i with the reference at i - latency.
        shifted = np.concatenate([truth[:1].repeat(latency), truth])[: len(truth)]
        cfg = MetricConfig(fs_hz=10_000, warm_up_s=warm_up_s)
        metrics = compute_metrics(
            shifted + error,
            truth,
            0.0,
            latency,
            cfg,
            roco_f_true=waveform.state.roco_f_true,
        )
        return bool(metrics["RMSE_HZ"]["value"] > 1e-9)

    n = len(truth)
    if not counted(0, n):
        return 0, 0
    low, high = 0, n
    while high - low > 1:  # first counted sample
        middle = (low + high) // 2
        low, high = (low, middle) if counted(0, middle) else (middle, high)
    first = low
    low, high = first, n
    while high - low > 1:  # last counted sample
        middle = (low + high) // 2
        low, high = (middle, high) if counted(middle, n) else (low, middle)
    return first, low + 1


def windows() -> list[dict[str, Any]]:
    """RMSE_HZ and tuning supports of every v2 winner on the 1 s records."""
    records = {
        "tone": ScenarioRegistry.build(TONE, {"T_s": 1.0}).build(),
        "step": ScenarioRegistry.build(STEP).build(),
    }
    rows = []
    with SAVED.open(encoding="utf-8") as stream:
        saved = [r for r in csv.DictReader(stream) if r["case"] in records]
    for row in saved:
        for label in ("v1", "v2"):
            if not row[f"{label}_params"]:
                continue
            estimator = EstimatorRegistry.build(row["method"])
            estimator.set_params(**json.loads(row[f"{label}_params"]))
            latency = int(estimator.latency_samples)
            first, end = _steady_outputs(records[row["case"]], latency, 0.1)
            start = int(row["warm_up_samples"]) if label == "v2" else 1000
            rows.append(
                {
                    "case": row["case"],
                    "method": row["method"],
                    "winner": label,
                    "latency_samples": latency,
                    "rmse_first": first,
                    "rmse_end": end,
                    "tuning_from": start,
                    "shared_samples": max(0, end - max(first, start)),
                },
            )
    return rows


def warm_ups() -> list[dict[str, Any]]:
    """The v2 winner of RLS on the step with metrics.warm_up_s raised too."""
    params = {"lam": 0.98, "win_smooth": 5, "decim": 10}
    rows = []
    for seconds in (1.0, 2.0):
        for warm_up_s in (0.1, 0.5):
            scenario = ScenarioRegistry.build(STEP, {"T_s": seconds})
            estimator = EstimatorRegistry.build("RLS")
            estimator.set_params(**params)
            cfg = MetricConfig(fs_hz=10_000, warm_up_s=warm_up_s)
            metrics = TraceRunner(cfg).run(scenario, estimator).metrics
            rows.append(
                {
                    "record_s": seconds,
                    "metrics_warm_up_s": warm_up_s,
                    "rmse_hz": metrics["RMSE_HZ"]["value"],
                    "dyn_rmse_hz": metrics["DYN_RMSE_HZ"]["value"],
                },
            )
    return rows


TABLES = {
    "frecuencia.csv": rates,
    "retencion-corta.csv": short_holds,
    "ventanas.csv": windows,
    "calentamiento.csv": warm_ups,
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["run"])
    parser.add_argument("out", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    _quiet()
    different = 0
    for name, build in TABLES.items():
        new = [{k: _cell(v) for k, v in row.items()} for row in build()]
        if not args.check:
            _write(args.out / name, new)
            continue
        with (args.out / name).open(encoding="utf-8") as stream:
            old = list(csv.DictReader(stream))
        different += abs(len(old) - len(new))
        different += sum(
            not all(_same(a[k], b[k]) for k in a) for a, b in zip(old, new)
        )
    if args.check:
        print(f"{different} rows differ")
        raise SystemExit(bool(different))


if __name__ == "__main__":
    main()
