"""Cross-check primary candidate windows and intervals against both frozen protocols."""

from __future__ import annotations

import numpy as np
import pytest

from openfreqbench.application.research_types import CASES, METHODS, Trial
from openfreqbench.metrics.candidate_report import paired_ci, window_scores
from openfreqbench.metrics.panel import WINDOWS, paired
from openfreqbench.metrics.research import _interval, score_trial
from openfreqbench.runners.candidate_data import Case
from openfreqbench.runners.candidate_report import _intervals, _scores
from openfreqbench.runners.panel_candidate import SPANS, shared_scores


def test_panel_intersections_and_paired_resampling_use_original_draws():
    rng = np.random.default_rng(733)
    reference = np.full(8001, 60.0)
    estimates = reference + rng.normal(0.0, 0.02, (17, 8001))
    estimates[0, 3001:3011] = np.nan
    control, cov, available = shared_scores(reference, estimates[1:], estimates[0])
    for i, key in enumerate(SPANS):
        rows = window_scores(reference, estimates, *WINDOWS[key], (None,) * 17)
        assert rows[0]["common"] / rows[0]["expected"] == cov[i]
        assert rows[0]["valid"] / rows[0]["expected"] == available[i]
        np.testing.assert_allclose(
            [r["rmse_mhz"] for r in rows],
            np.roll(control[i], 1),
            rtol=1e-12,
        )
    draws = rng.normal(size=(60, 2))
    _, lo, hi, _ = paired(draws)
    np.testing.assert_allclose(
        _intervals(draws.T.tolist(), True),
        np.column_stack((lo, hi)),
        atol=1e-12,
    )
    assert paired_ci(draws[:, 0].tolist()) == _interval(draws[:, 0].tolist())


def test_research_alignment_and_duplicate_seed_rejection():
    estimates = np.full((3, 20000), 60.002)
    estimates[0, 5000:5002] = np.nan

    def read(block: int) -> Trial:
        return Trial(
            CASES[0],
            41000 + block,
            "a" * 64,
            np.arange(20000) / 10000,
            np.zeros(20000),
            np.full(20000, 60.0),
            estimates,
            (None,) * 3,
        )

    case = Case(CASES[0], "Fault", METHODS, 1, 5000, {"1cy": (5000, 5167)}, read)
    saved = score_trial(read(0))
    for original, export in zip(saved[:3], _scores(case), strict=True):
        assert original["rmse_mhz"] == pytest.approx(export["rmse_mhz"])
        assert (export["common"], export["expected"]) == (165, 167)
    repeated = Case(CASES[0], "Fault", METHODS, 2, 5000, case.windows, read)
    rows = _scores(repeated)
    assert len(rows) == 6
    assert all(r["reason"] == "duplicate_input" and r["rmse_mhz"] is None for r in rows)
