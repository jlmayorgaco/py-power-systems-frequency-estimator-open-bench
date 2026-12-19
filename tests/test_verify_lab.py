"""Evidence is rescorable independently of browser scheduling and code."""

import json

import pytest
from scripts.review243 import validate
from scripts.verify_lab import CONTROLS, ENGINE, draft, verify


def evidence():
    return dict(
        protocol="241-v1",
        scope="exploratory",
        total=1,
        complete=True,
        engine=ENGINE,
        methods=CONTROLS,
        scenario="jump",
        spec=None,
        candidate=None,
        trials=[
            dict(
                id=0,
                samples=[[60.0] * 5000, [61.0] * 5000],
                score=dict(shared=5000, valid=[5000, 5000], rmse=[0.0, 1.0]),
            ),
        ],
    )


def test_scores_private_by_default(tmp_path):
    data = evidence()
    assert verify(data)["delta_hz"] == [0.0, 1.0]
    folder = tmp_path / "review"
    m = draft(data, folder, "CC0-1.0")
    assert not validate(m)["publication_consent"]
    assert m["rmse_hz"] == 1
    assert json.loads((folder / "manifest.json").read_text()) == m
    assert "samples" not in json.dumps(m)


def test_drift_and_incomplete():
    data = evidence()
    data["total"] = 10
    with pytest.raises(ValueError):
        verify(data)
    data["complete"] = False
    assert verify(data)["missing"] == 9
    data["trials"][0]["samples"][1][4] = 60.0
    with pytest.raises(ValueError):
        verify(data)


def test_mask_withholding_and_duplicate():
    data = evidence()
    trial = data["trials"][0]
    trial["samples"][0][:251] = [None] * 251
    trial["score"] = dict(shared=4749, valid=[4749, 5000], rmse=[None, None])
    assert verify(data)["withheld"] == 1
    data.update(total=10, complete=False, trials=[trial, trial])
    with pytest.raises(ValueError):
        verify(data)
