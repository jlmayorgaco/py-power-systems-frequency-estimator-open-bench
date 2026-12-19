"""The overhead diagnostic must preserve pairing and keep the CI budget fixed."""

import pytest
from scripts.observer232 import REPETITIONS, STARTS, summarize


def fixture():
    return [
        {
            "pairs_ns": [
                {"order": "BA" if j % 2 else "AB", "baseline": 100, "model": 105}
                for j in range(REPETITIONS)
            ],
        }
        for _ in range(STARTS)
    ]


def test_medians_and_uncertainty_use_interpreter_clusters():
    rows = fixture()
    rows[0]["pairs_ns"][0]["model"] = 10**7
    out = summarize(rows)
    assert out["median_ci_style_fraction"] == out["threshold_fraction"] == 0.05
    assert out["ci_style_exceedances"] == 0
    assert out["paired_median_interval"] == [0.05, 0.05]
    assert out["pooled_descriptive_min_median_max"][2] > 100
    for pair in rows[0]["pairs_ns"]:
        pair["model"] = 107
    assert summarize(rows)["ci_style_exceedances"] == 1


@pytest.mark.parametrize(
    "key,value",
    [("baseline", 0), ("model", None), ("order", "BA")],
)
def test_invalid_or_unbalanced_pairs_raise(key, value):
    rows = fixture()
    rows[-1]["pairs_ns"][0][key] = value
    with pytest.raises(ValueError):
        summarize(rows)
    with pytest.raises(ValueError):
        summarize(rows[:-1])
