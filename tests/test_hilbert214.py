import numpy as np
import pytest
from scripts.hilbert214 import controls, estimate, measure, summarize


def test_disjoint_masks_keep_marginal_scores():
    y = np.full((2, 8001), np.nan)
    y[0, 3001:5501] = 58.0
    y[1, 5501:] = 60.0
    row = measure(y, np.full(8001, 60.0))
    assert row["shared"] == 0 and row["delta_hz"] is None
    assert row["legacy_rmse"] == 2.0
    assert row["median5_rmse"] == 0.0


def test_support_boundary_and_withheld_aggregate():
    truth = np.full(8001, 60.0)
    y = np.full((2, 8001), 60.0)
    y[0, :3251] = np.nan
    good = dict(case="holdout", nominal=60, **measure(y, truth))
    assert good["delta_hz"] == 0 and good["shared"] == 4750
    y[0, 3251] = np.nan
    bad = dict(case="holdout", nominal=60, **measure(y, truth))
    assert bad["delta_hz"] is None
    assert next(summarize([good] * 56 + [bad] * 4))["paired_delta_hz"] is None
    assert next(summarize([good] * 57 + [bad] * 3))["paired_delta_hz"] == 0.0


@pytest.mark.parametrize("policy", ["legacy", "median5"])
def test_flat_has_no_output_and_polarity_is_symmetric(policy):
    cases = {name: x for name, x, _ in controls()}
    assert np.isnan(estimate(cases["flat"], policy)).all()
    x = cases["single-positive"]
    np.testing.assert_allclose(
        estimate(x, policy),
        estimate(-x, policy),
        equal_nan=True,
    )


def test_audit_rejects_missing_study(tmp_path):
    from scripts.check_hilbert214 import main

    (tmp_path / "blocks.csv").write_text("case,nominal,seed\n", encoding="utf8")
    with pytest.raises(ValueError, match="registered blocks"):
        main(tmp_path, tmp_path)
