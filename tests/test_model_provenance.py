"""Training provenance and the accuracy gate for learned estimators (#281)."""

from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from openfreqbench.application import model_audit as audit
from openfreqbench.application.model_inventory import _corpus, inventory
from openfreqbench.application.model_provenance import (
    HOLDOUT_SEED,
    SCHEMA,
    TONE_USE,
    Evaluation,
    Segment,
    heldout_tones,
    provenance_record,
    qualify,
    score_tones,
)
from openfreqbench.estimators.monophasic.f4_data_driven._learning import (
    CORPUS_SEED,
    ENCODER_SEED,
)
from openfreqbench.estimators.registry import EstimatorRegistry

FS = 10_000.0
TRAINING_RECORDING = f"synthetic_sine_40_80_hz_v1/{CORPUS_SEED}"


def _card(name):
    return next(card for card in inventory() if card["name"] == name)


def _codes(result):
    return [reason["code"] for reason in result["reasons"]]


def _confirmation(seed=281001, traces=8, samples=512):
    """Fresh tones for the test only. The repository registers no such split."""
    rng = np.random.default_rng(seed)
    hz = rng.uniform(42.0, 78.0, traces)
    phase = rng.uniform(-np.pi, np.pi, (traces, 1))
    x = np.sin(2 * np.pi * hz[:, None] * np.arange(samples) / FS + phase)
    segments = tuple(
        Segment(f"test-only/{seed}", i * samples, (i + 1) * samples)
        for i in range(traces)
    )
    return Evaluation(f"test-only/{seed}", TONE_USE, FS, x, hz, segments, seed)


def _register(record, evaluation):
    record = deepcopy(record)
    record["splits"]["confirmation"] = {
        "id": evaluation.split_id,
        "sha256": evaluation.sha256,
    }
    return record


@pytest.fixture
def fitted():
    model = EstimatorRegistry.build("MLP_Window")
    evaluation = _confirmation()
    record = provenance_record(_card("MLP_Window"), model)
    return model, _register(record, evaluation), evaluation


def test_every_registered_model_has_a_complete_record():
    rows = [provenance_record(card) for card in inventory()]
    assert len(rows) == 10
    for row in rows:
        assert row["schema"] == SCHEMA
        assert len(row["code"]["sha256"]) == len(row["preprocessing"]["sha256"]) == 64
        assert row["weights"]["status"] in {"no_weights_file", "unavailable"}
        assert row["weights"]["reason"]
        assert row["permitted_uses"]
        assert set(row["splits"]) == {"train", "calibration", "confirmation"}
        # Registering a confirmation split is a maintainer decision.
        assert row["splits"]["confirmation"] is None
    assert sum(row["learned"] for row in rows) == 9


def test_fitted_example_is_reproducible_and_can_qualify(fitted):
    model, record, evaluation = fitted
    assert record["parameters"]["status"] == "fitted"
    assert record["weights"]["status"] == "no_weights_file"
    assert record == _register(
        provenance_record(_card("MLP_Window"), EstimatorRegistry.build("MLP_Window")),
        evaluation,
    )
    refit = type(model)._calibrate.__wrapped__(
        type(model),
        model._fs,
        model._length,
        model._stride,
    )
    np.testing.assert_allclose(refit.readout, model._model.readout, rtol=1e-8)
    result = qualify(record, evaluation, model)
    assert result["reasons"] == []
    assert result["status"] == "accuracy_qualified"
    assert result["evaluation"]["sha256"] == evaluation.sha256


def test_shipped_records_stay_diagnostic_without_confirmation(fitted):
    model, _, evaluation = fitted
    record = provenance_record(_card("MLP_Window"), model)
    result = qualify(record, evaluation, model)
    assert result["status"] == "diagnostic_only"
    assert _codes(result) == ["confirmation_unregistered"]


def test_confirmation_is_bound_to_content(fitted):
    model, record, evaluation = fitted
    for changed in (
        replace(evaluation, voltages=evaluation.voltages * 1.01),
        replace(evaluation, reference_hz=evaluation.reference_hz + 0.01),
        replace(evaluation, split_id="other"),
    ):
        assert _codes(qualify(record, changed, model)) == ["confirmation_mismatch"]


@pytest.mark.parametrize("transform", [lambda x: x, lambda x: -0.4 * x[::-1]])
def test_training_waveform_rejected_even_when_registered(fitted, transform):
    model, record, evaluation = fitted
    corpus, hz = _corpus(FS, 512)
    voltages, reference = evaluation.voltages.copy(), evaluation.reference_hz.copy()
    voltages[3], reference[3] = transform(corpus[17]), hz[17]
    leaked = replace(evaluation, voltages=voltages, reference_hz=reference)
    result = qualify(_register(record, leaked), leaked, model)
    assert result["status"] == "diagnostic_only"
    assert _codes(result) == ["waveform_overlap"]


@pytest.mark.parametrize("seed", [CORPUS_SEED, ENCODER_SEED])
def test_training_seed_rejected(fitted, seed):
    model, record, evaluation = fitted
    assert _codes(qualify(record, replace(evaluation, seed=seed), model)) == [
        "seed_overlap",
    ]


@pytest.mark.parametrize(
    ("start", "expected"),
    [(512 * 512 - 1, ["segment_overlap"]), (512 * 512, [])],
)
def test_recording_segments_are_half_open(fitted, start, expected):
    model, record, evaluation = fitted
    segments = (
        Segment(TRAINING_RECORDING, start, start + 512),
        *evaluation.segments[1:],
    )
    result = qualify(record, replace(evaluation, segments=segments), model)
    assert _codes(result) == expected


def test_calibration_segments_and_undeclared_origin(fitted):
    model, record, evaluation = fitted
    first = evaluation.segments[0]
    record["splits"]["calibration"] = {"segments": [[first.recording, 100, 101]]}
    assert _codes(qualify(record, evaluation, model)) == ["segment_overlap"]
    record["splits"]["calibration"] = None
    assert _codes(qualify(record, replace(evaluation, segments=()), model)) == [
        "segments_undeclared",
    ]


def test_use_outside_the_permitted_list(fitted):
    model, record, evaluation = fitted
    result = qualify(record, replace(evaluation, use="field-recording"), model)
    assert _codes(result) == ["use_not_permitted"]


def test_changed_preprocessing_parameters_and_code(fitted):
    model, record, evaluation = fitted
    hop = EstimatorRegistry.build("MLP_Window", {"hop_size": 64})
    assert _codes(qualify(record, evaluation, hop)) == ["preprocessing_changed"]
    for part in ("parameters", "code"):
        tampered = deepcopy(record)
        tampered[part]["sha256"] = "0" * 64
        assert _codes(qualify(tampered, evaluation, model)) == [f"{part}_changed"]


def test_leaking_reset_is_rejected(fitted, monkeypatch):
    model, record, evaluation = fitted
    monkeypatch.setattr(model, "reset", lambda: None)
    assert "reset_not_clean" in _codes(qualify(record, evaluation, model))


@pytest.mark.parametrize("valid", [True, False])
def test_nominal_stub_is_rejected(fitted, monkeypatch, valid):
    model, record, evaluation = fitted
    output = SimpleNamespace(frequency_hz=60.0, valid=valid)
    monkeypatch.setattr(model, "update", lambda *_: output)
    assert _codes(qualify(record, evaluation, model)) == ["stub_output"]


def test_execution_error_is_recorded(fitted, monkeypatch):
    model, record, evaluation = fitted

    def broken(*_):
        raise RuntimeError("no backend")

    monkeypatch.setattr(model, "update", broken)
    result = qualify(record, evaluation, model)
    assert result["reasons"] == [
        {"code": "execution_failed", "detail": "RuntimeError: no backend"},
    ]


def test_unsuitable_evaluation_inputs(fitted):
    model, record, evaluation = fitted
    short = _confirmation(samples=256)
    assert "evaluation_input_invalid" in _codes(qualify(record, short, model))
    same = replace(evaluation, reference_hz=np.full(8, 60.0))
    codes = _codes(qualify(_register(record, same), same, model))
    assert codes == ["evaluation_input_invalid"]
    with pytest.raises(ValueError, match="one segment"):
        replace(evaluation, segments=evaluation.segments[:-1])
    with pytest.raises(ValueError, match="finite"):
        replace(evaluation, voltages=np.full((8, 512), np.nan))
    with pytest.raises(ValueError, match="schema"):
        qualify({**record, "schema": "v0"}, evaluation, model)


def test_unavailable_checkpoint_stays_visible(tmp_path):
    """A missing file and a changed file keep PI_GRU listed with its reasons."""
    changed = tmp_path / "changed.pt"
    changed.write_bytes(b"not a checkpoint")
    tones = heldout_tones()
    for path, reason in (
        (None, "missing_checkpoint"),
        (changed, "checkpoint_hash_mismatch"),
    ):
        row = audit._inspect(_card("PI_GRU"), path, audit.SEED, tmp_path)
        audit._assess(row, path, tones)
        assert row["provenance"]["weights"]["status"] == "unavailable"
        assert row["provenance"]["weights"]["reason"] == reason
        assert row["heldout"] is None and row["memory"] is None
        check = row["qualification"]
        assert check["status"] == "diagnostic_only"
        assert check["reasons"][0] == {"code": "weights_unavailable", "detail": reason}
        assert {"preprocessing_unknown", "training_split_unknown"} <= set(_codes(check))


def test_registered_pi_gru_stub_cannot_be_scored():
    """Without weights the registered class returns 60 Hz marked invalid."""
    with pytest.warns(UserWarning, match="STUB"):
        model = EstimatorRegistry.build("PI_GRU", {"weights_path": ""})
        record = provenance_record(_card("PI_GRU"), model)
        codes = _codes(qualify(record, _confirmation(), model))
    assert record["parameters"]["sha256"] is None
    assert {"weights_unavailable", "stub_output"} <= set(codes)


def test_numerical_method_is_not_a_learned_model():
    result = qualify(provenance_record(_card("Koopman_RKDPMU")), _confirmation())
    assert result["status"] == "not_applicable"
    assert _codes(result) == ["not_a_learned_model"]


def test_heldout_diagnostic_reproduces_published_errors():
    """learning-040.md reports 1.994 and 37.009 mHz for MLP_Window."""
    tones = heldout_tones()
    assert HOLDOUT_SEED not in {CORPUS_SEED, ENCODER_SEED}
    model = EstimatorRegistry.build("MLP_Window")
    for name, rmse in (("clean", 0.001994), ("30dB", 0.037009)):
        score = score_tones(model, tones[name])
        assert score["valid"] == score["traces"] == 64
        assert score["rmse_hz"] == pytest.approx(rmse, abs=1e-6)


def test_invalid_heldout_traces_stay_in_the_count():
    model = SimpleNamespace(
        reset=lambda: None,
        update=lambda *_: SimpleNamespace(frequency_hz=60.0, valid=False),
    )
    score = score_tones(model, _confirmation())
    assert (score["traces"], score["valid"], score["rmse_hz"]) == (8, 0, None)
