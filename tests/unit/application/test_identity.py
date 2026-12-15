"""The evaluation may change without invalidating a prediction."""

from dataclasses import replace

import numpy as np
import pytest

from openfreqbench.application.identity import digest, evaluation_id, prediction_id
from openfreqbench.application.paired import EventCase, Prediction
from openfreqbench.application.protocol import EvaluationProtocol


def test_prediction_and_evaluation_invalidate_independently():
    t = np.arange(100) / 100
    case = EventCase("test", 1, 100, 60, 0.1, t, t, t + 60)
    method = {"id": "mock", "config": {"fs": 100}}
    pred = Prediction("mock", t + 61, np.ones(100, dtype=bool), ())
    rule = EvaluationProtocol.event(60)

    def key(c):
        return prediction_id(c, method, backend="python", code="v1")

    def score(c):
        return evaluation_id(c, pred, key(c), rule)

    for changed in [
        replace(case, reference_hz=None),
        replace(case, event_s=0.2),
        replace(case, reference_hz=t + 62),
    ]:
        assert key(changed) == key(case)
        assert score(changed) != score(case)
    voltage = replace(case, v_pu=t + 1)
    assert key(voltage) != key(case) and score(voltage) != score(case)
    assert evaluation_id(
        case,
        pred,
        key(case),
        EvaluationProtocol.event(60, window_ms=50),
    ) != score(case)
    assert evaluation_id(
        case,
        replace(pred, valid=~pred.valid),
        key(case),
        rule,
    ) != score(case)
    assert prediction_id(case, method, backend="python", code="v2") != key(case)
    assert prediction_id(
        case,
        method,
        backend="python",
        code="v1",
        weights="abc",
    ) != key(case)


def test_canonical_json():
    assert digest({"a": 2, "b": 3}) == digest({"b": 3, "a": 2})
    with pytest.raises(ValueError):
        digest({"foo": np.nan})
