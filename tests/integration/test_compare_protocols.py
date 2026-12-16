"""Protocol variants rescore verified stored predictions without estimator calls."""

import numpy as np
import pytest

from openfreqbench.application.compare_protocols import ProtocolRules, compare_protocols
from openfreqbench.application.paired import EventCase, PairedTrial, score_prediction
from openfreqbench.application.protocol import EvaluationProtocol
from openfreqbench.application.spec import ExperimentSpec, MethodSpec
from openfreqbench.io.trace_store import DirectoryTraceStore


def _store(tmp_path, errors=(0.01, 0.04, 0.08), reference=True):
    fs = 1000.0
    time_s = np.arange(1000) / fs
    protocol = EvaluationProtocol.event(60)
    plan = ExperimentSpec(
        "protocol-comparison-fixture",
        "protocol-fixture",
        (("event_s", 0.1), ("fs_hz", fs), ("nominal_hz", 60.0)),
        (MethodSpec("stored-method", "default", ()),),
        0,
        tuple(range(10, 10 + len(errors))),
        protocol,
        "python",
        1,
    )
    trials = []
    for seed, error in zip(plan.seeds, errors, strict=True):
        ref = (
            np.full(time_s.shape, 60.0)
            if reference is True
            else np.full(time_s.shape, np.nan) if reference is None else None
        )
        case = EventCase(
            "protocol-fixture",
            seed,
            fs,
            60.0,
            0.1,
            time_s,
            np.sin(2 * np.pi * 60 * time_s),
            ref,
        )
        prediction = score_prediction(
            case,
            "stored-method",
            "python-sample",
            np.full(time_s.shape, 60.0 + error),
            np.ones(time_s.shape, dtype=bool),
            protocol.resolve(case),
        )
        trials.append(PairedTrial(case, case.signal_sha256(), (prediction,)))
    store = DirectoryTraceStore(tmp_path / "study")
    store.save(plan, trials, {"code_sha256": "fixture-code-v1"})
    return store


def _rules(protocol_id, threshold, *, fs_hz=None):
    return ProtocolRules(
        protocol_id,
        threshold,
        0.0,
        0.9,
        inclusive=True,
        expected_fs_hz=fs_hz,
    )


def test_relaxing_inclusive_error_limit_reclassifies_only_middle_error(tmp_path):
    result = compare_protocols(
        _store(tmp_path),
        _rules("limit-030", 0.03),
        _rules("limit-050", 0.05),
    )
    assert (result.stable_pass, result.reclassified, result.stable_fail) == (1, 1, 1)
    assert result.not_evaluable == 0
    changed = [
        item for item in result.outcomes if item.classification == "reclassified"
    ]
    assert [item.seed for item in changed] == [11]
    assert changed[0].original_max_abs_error_hz == pytest.approx(0.04)
    assert changed[0].candidate_max_abs_error_hz == pytest.approx(0.04)
    assert result.original_protocol_id == "limit-030"
    assert result.candidate_protocol_id == "limit-050"
    assert result.study_code_sha256 == "fixture-code-v1"


def test_missing_reference_stays_not_evaluable_and_requires_no_estimator(tmp_path):
    result = compare_protocols(
        _store(tmp_path, errors=(0.01,), reference=False),
        _rules("limit-030", 0.03),
        _rules("limit-050", 0.05),
    )
    assert result.not_evaluable == 1
    assert result.outcomes[0].original_pass is None
    assert result.outcomes[0].candidate_pass is None
    assert result.outcomes[0].causes == ("no_reference",)


def test_null_reference_is_not_a_pass(tmp_path):
    result = compare_protocols(
        _store(tmp_path, errors=(0.01,), reference=None),
        _rules("limit-030", 0.03),
        _rules("limit-050", 0.05),
    )
    assert result.not_evaluable == 1
    assert "invalid_reference" in result.outcomes[0].causes


def test_incompatible_sampling_grid_requires_adequate_traces(tmp_path):
    result = compare_protocols(
        _store(tmp_path, errors=(0.01,)),
        _rules("limit-030", 0.03, fs_hz=1000),
        _rules("limit-050", 0.05, fs_hz=2000),
    )
    assert result.not_evaluable == 1
    assert result.rerun_required
    assert "incompatible_grid" in result.outcomes[0].causes
