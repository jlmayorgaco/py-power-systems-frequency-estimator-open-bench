"""
Grid Search Optimization (GSO) runner — external to BaseEstimator.
Extracted from pfebench/estimators/base.py BaseEstimator.optimize().
"""

from __future__ import annotations

import itertools
import logging
import traceback
from typing import Any

import numpy as np

from openfreqbench.estimators._base import BaseEstimator

log = logging.getLogger("ofb.tuning.grid_search")


class TuningRunner:
    """
    Runs grid search over tuning_ranges() of an estimator.
    This is the canonical replacement for BaseEstimator.optimize().
    """

    def run(
        self,
        estimator: BaseEstimator,
        v: np.ndarray[Any, Any],
        f_true: np.ndarray[Any, Any],
        metric: str = "RMSE_HZ",
        scenario_id: str | None = None,
        allow_test_scenarios: bool = False,
    ) -> tuple[dict[str, Any], float]:
        # OFB-029: enforce tuning/testing firewall before any computation
        if scenario_id is not None:
            from openfreqbench.scenarios.registry import ScenarioRegistry

            ScenarioRegistry.check_tuning_allowed(
                scenario_id,
                allow_test_scenarios=allow_test_scenarios,
            )
        from openfreqbench.metrics.frequency import rmse

        est_name = getattr(estimator, "NAME", type(estimator).__name__)
        definitions = estimator.tuning_ranges()
        if not definitions:
            log.debug("%s: no tuning params defined, returning defaults.", est_name)
            return estimator._params.copy(), float("nan")

        param_names = [p.name for p in definitions]
        param_grids = [p.generate_grid() for p in definitions]
        combos = list(itertools.product(*param_grids))

        best_score = float("inf")
        best_cfg = estimator._params.copy()
        failed_trials = 0

        log.debug("%s: grid search over %d combinations.", est_name, len(combos))

        for vals in combos:
            cfg = dict(zip(param_names, vals))
            estimator.set_params(**cfg)
            try:
                f_est = estimator.run(v)
                n = min(len(f_est), len(f_true))
                wu = max(10, n // 10)
                score = float(rmse(f_est[wu:n] - f_true[wu:n]))
                if score < best_score:
                    best_score = score
                    best_cfg = cfg.copy()
            except Exception as exc:
                failed_trials += 1
                log.debug(
                    "%s: trial failed with params=%s: %s\n%s",
                    est_name,
                    cfg,
                    exc,
                    traceback.format_exc(),
                )

        if failed_trials:
            log.warning(
                "%s: %d/%d tuning trials failed (invalid).",
                est_name,
                failed_trials,
                len(combos),
            )

        valid_trials = len(combos) - failed_trials
        if valid_trials == 0:
            log.warning(
                "%s: all tuning trials failed — returning default config.",
                est_name,
            )
            estimator.set_params(**estimator.default_config())
            return estimator._params.copy(), float("nan")

        log.debug(
            "%s: best score=%.6f Hz from %d valid/%d total trials. Best params: %s",
            est_name,
            best_score,
            valid_trials,
            len(combos),
            best_cfg,
        )
        estimator.set_params(**best_cfg)
        return best_cfg, best_score
