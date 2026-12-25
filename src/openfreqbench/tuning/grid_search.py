"""
Grid Search Optimization (GSO) runner — external to BaseEstimator.
Extracted from pfebench/estimators/base.py BaseEstimator.optimize().
"""

from __future__ import annotations

import itertools
import logging
import math
from typing import Any

import numpy as np

from openfreqbench.estimators._base import BaseEstimator
from openfreqbench.tuning.models import (
    GridSearchOutcome,
    NoValidTrialError,
    TuningFailure,
)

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
    ) -> GridSearchOutcome:
        """Return ``(best_params, best_score)`` with the failed trials attached.

        A candidate that raises, or whose score is not finite, is recorded in
        ``.failures`` and skipped. ``NoValidTrialError`` is raised when every
        candidate fails; the estimator then keeps its original parameters.
        """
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
            return GridSearchOutcome(estimator._params.copy(), float("nan"))

        param_names = [p.name for p in definitions]
        param_grids = [p.generate_grid() for p in definitions]
        combos = list(itertools.product(*param_grids))

        # The first max(10, n // 10) samples are warm-up, so none are left to score.
        if min(len(v), len(f_true)) <= 10:
            raise ValueError("Record too short to score: need more than 10 samples")

        best_score = float("inf")
        original_cfg = estimator._params.copy()
        best_cfg = original_cfg
        failures: list[TuningFailure] = []

        log.debug("%s: grid search over %d combinations.", est_name, len(combos))

        for vals in combos:
            cfg = dict(zip(param_names, vals))
            stage = "configure"
            try:
                estimator.set_params(**cfg)
                stage = "run"
                f_est = estimator.run(v)
                stage = "metric"
                n = min(len(f_est), len(f_true))
                wu = max(10, n // 10)
                score = float(rmse(f_est[wu:n] - f_true[wu:n]))
                if not math.isfinite(score):
                    raise ValueError("Objective returned a nonfinite score")
            except Exception as exc:
                failures.append(
                    TuningFailure.from_exception(est_name, cfg, stage, exc),
                )
                log.debug(
                    "%s: trial failed at %s with params=%s",
                    est_name,
                    stage,
                    cfg,
                    exc_info=True,
                )
                continue
            if score < best_score:
                best_score = score
                best_cfg = cfg.copy()

        if failures:
            log.warning(
                "%s: %d/%d tuning trials failed; first at %s: %s: %s",
                est_name,
                len(failures),
                len(combos),
                failures[0].stage,
                failures[0].error_type,
                failures[0].diagnostic,
            )

        valid_trials = len(combos) - len(failures)
        if valid_trials == 0:
            estimator.set_params(**original_cfg)
            raise NoValidTrialError(est_name, tuple(failures))

        log.debug(
            "%s: best score=%.6f Hz from %d valid/%d total trials. Best params: %s",
            est_name,
            best_score,
            valid_trials,
            len(combos),
            best_cfg,
        )
        estimator.set_params(**best_cfg)
        return GridSearchOutcome(best_cfg, best_score, tuple(failures))
