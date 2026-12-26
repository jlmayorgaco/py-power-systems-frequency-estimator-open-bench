"""Training provenance and the accuracy gate for learned estimators (#281)."""

from copy import deepcopy
from dataclasses import replace
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from openfreqbench.application import model_audit as audit
from openfreqbench.application.model_inventory import (
    PI_GRU_CANDIDATES,
    _corpus,
    inventory,
)
from openfreqbench.application.model_provenance import (
    AUDIT_SEED,
    HOLDOUT_SEED,
    SCHEMA,
    TONE_USE,
    Evaluation,
    Segment,
    _execution_reasons,
    heldout_tones,
    provenance_record,
    qualify,
    score_tones,
    stimulus,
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
    assert _codes(result) == ["waveform_overlap", "training_tone_reused"]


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
    record["splits"]["calibration"] = {
        "id": "calibration",
        "sha256": "a" * 64,
        "segments": [[first.recording, 100, 101]],
    }
    assert _codes(qualify(record, evaluation, model)) == ["segment_overlap"]
    record["splits"]["calibration"] = None
    assert _codes(qualify(record, evaluation, model)) == ["split_malformed"]
    record = _register(provenance_record(_card("MLP_Window"), model), evaluation)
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
        assert {"preprocessing_unverified", "training_split_unknown"} <= set(
            _codes(check),
        )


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


def _set(*path, value):
    def edit(record):
        block = record
        for key in path[:-1]:
            block = block[key]
        block[path[-1]] = value

    return edit


PLACEHOLDER = {"id": "", "sha256": "TODO", "segments": []}


@pytest.mark.parametrize(
    ("edit", "expected"),
    [
        (_set("splits", "train", value={}), ["record_altered", "split_malformed"]),
        (
            _set("splits", "train", value=PLACEHOLDER),
            ["record_altered", "split_malformed"],
        ),
        (_set("splits", "train", "sha256", value="b" * 64), ["record_altered"]),
        (
            _set("splits", "train", "segments", value=[]),
            ["record_altered", "split_malformed"],
        ),
        (_set("splits", value={}), ["record_altered"]),
        (_set("architecture", value=None), ["record_altered"]),
        (_set("model_id", value=""), ["record_altered"]),
        (_set("license", value=None), ["record_altered"]),
        (_set("weights", value=None), ["record_altered"]),
        (_set("learned", value=False), ["record_altered"]),
        (_set("kind", value="checkpoint"), ["record_altered"]),
        (_set("permitted_uses", value=["diagnostic", "x"]), ["record_altered"]),
        (_set("extra", value=1), ["record_altered"]),
        # The stored hash is recomputed, so an edit under the old hash is visible.
        (_set("preprocessing", "scaling", value="none"), ["preprocessing_changed"]),
        (
            _set("parameters", "sha256", value=None),
            ["parameters_unavailable", "parameters_changed"],
        ),
    ],
)
def test_edited_record_is_refused(fitted, edit, expected):
    model, record, evaluation = fitted
    edit(record)
    result = qualify(record, evaluation, model)
    assert result["status"] == "diagnostic_only"
    assert _codes(result) == expected


def test_record_survives_json_and_ignores_the_commit(fitted):
    model, record, evaluation = fitted
    record = json.loads(json.dumps(record))
    record["revision"] = {"sha": "0" * 40, "dirty": False}
    assert qualify(record, evaluation, model)["status"] == "accuracy_qualified"


def test_forged_use_is_refused(fitted):
    model, record, evaluation = fitted
    record["permitted_uses"] = ["x"]
    codes = _codes(qualify(record, replace(evaluation, use="x"), model))
    assert codes == ["record_altered", "use_not_permitted"]


def test_forged_kind_does_not_skip_the_copy_search(fitted):
    model, record, evaluation = fitted
    corpus, _ = _corpus(FS, 512)
    voltages = evaluation.voltages.copy()
    voltages[3] = corpus[17]
    leaked = replace(evaluation, voltages=voltages)
    record = _register(record, leaked)
    record["kind"] = "checkpoint"
    codes = _codes(qualify(record, leaked, model))
    assert codes == ["record_altered", "waveform_overlap"]


@pytest.mark.parametrize("segments", [None, [["cal", 0, 512]]])
def test_calibration_content_cannot_confirm(fitted, segments):
    model, record, evaluation = fitted
    split = {"id": "cal", "sha256": evaluation.sha256}
    if segments:
        split["segments"] = segments
    record["splits"]["calibration"] = split
    expected = ["split_reused"] if segments else ["split_malformed", "split_reused"]
    assert _codes(qualify(record, evaluation, model)) == expected


def test_whole_training_split_cannot_confirm(fitted):
    model, record, _ = fitted
    corpus, hz = _corpus(FS, 512)
    segments = tuple(Segment("new", i * 512, (i + 1) * 512) for i in range(512))
    evaluation = Evaluation("new", TONE_USE, FS, corpus, hz, segments, 5)
    codes = _codes(qualify(_register(record, evaluation), evaluation, model))
    assert codes == ["split_reused", "waveform_overlap", "training_tone_reused"]


@pytest.mark.parametrize("name", ["", "  "])
def test_empty_confirmation_identifier(fitted, name):
    model, record, evaluation = fitted
    evaluation = replace(evaluation, split_id=name)
    codes = _codes(qualify(_register(record, evaluation), evaluation, model))
    assert codes == ["split_malformed"]


@pytest.mark.parametrize("sha", ["TODO", "", None, "A" * 64])
def test_malformed_confirmation_hash(fitted, sha):
    model, record, evaluation = fitted
    record["splits"]["confirmation"]["sha256"] = sha
    assert _codes(qualify(record, evaluation, model)) == ["split_malformed"]


@pytest.mark.parametrize("case", ["clean", "30dB"])
def test_published_holdout_cannot_confirm(fitted, case):
    model, record, evaluation = fitted
    holdout = heldout_tones()[case]
    result = qualify(_register(record, holdout), holdout, model)
    assert _codes(result) == ["published_data"]
    detail = result["reasons"][0]["detail"]
    assert "the seed, a waveform, a reference frequency" in detail
    # Neither a new seed nor new noise hides the published tones.
    renamed = replace(
        holdout,
        split_id="new",
        seed=5,
        voltages=holdout.voltages
        + 1e-3 * np.random.default_rng(5).normal(size=(64, 512)),
    )
    assert _codes(qualify(_register(record, renamed), renamed, model)) == [
        "published_data",
    ]
    # A single copied trace is found under another reference frequency.
    voltages = evaluation.voltages.copy()
    voltages[2] = holdout.voltages[40]
    mixed = replace(evaluation, voltages=voltages)
    assert _codes(qualify(_register(record, mixed), mixed, model)) == ["published_data"]


def test_audit_stimulus_cannot_confirm(fitted):
    model, record, evaluation = fitted
    voltages, reference = evaluation.voltages.copy(), evaluation.reference_hz.copy()
    voltages[0], reference[0] = stimulus(57, 512), 57.0
    copied = replace(evaluation, voltages=voltages, reference_hz=reference)
    assert _codes(qualify(_register(record, copied), copied, model)) == [
        "published_data",
    ]
    seeded = replace(evaluation, seed=AUDIT_SEED)
    assert _codes(qualify(record, seeded, model)) == ["published_data"]


def test_missing_or_invalid_seed(fitted):
    model, record, evaluation = fitted
    undeclared = replace(evaluation, seed=None)
    assert _codes(qualify(record, undeclared, model)) == ["seed_undeclared"]
    for seed in (-1, "197040", 1.0, True):
        with pytest.raises(ValueError, match="seed"):
            replace(evaluation, seed=seed)


@pytest.mark.parametrize("change", ["shift", "offset", "noise"])
def test_modified_training_tone_is_found_by_its_reference(fitted, change):
    """The copy search misses these. The declared reference frequency reveals them."""
    model, record, evaluation = fitted
    corpus, hz = _corpus(FS, 512)
    x = {
        "shift": np.column_stack((corpus[:8, 1:], corpus[:8, 1])),
        "offset": corpus[:8] + 1e-3,
        "noise": corpus[:8] + 1e-6 * np.random.default_rng(0).normal(size=(8, 512)),
    }[change]
    if change == "shift":
        rng = np.random.default_rng(CORPUS_SEED)
        f, phase = rng.uniform(40, 80, 512), rng.uniform(0, 2 * np.pi, 512)
        x = np.sin(2 * np.pi * f[:8, None] * np.arange(1, 513) / FS + phase[:8, None])
    leaked = replace(evaluation, voltages=x, reference_hz=hz[:8])
    codes = _codes(qualify(_register(record, leaked), leaked, model))
    assert codes == ["training_tone_reused"]


def test_known_gap_modified_training_tone_with_another_reference(fitted):
    """Documented limit: an offset copy with a false reference is not detected."""
    model, record, evaluation = fitted
    voltages = evaluation.voltages.copy()
    voltages[3] = _corpus(FS, 512)[0][17] + 1e-3
    leaked = replace(evaluation, voltages=voltages)
    assert qualify(_register(record, leaked), leaked, model)["reasons"] == []


def test_sampling_rate_must_match_the_model(fitted):
    model, record, evaluation = fitted
    codes = _codes(qualify(record, replace(evaluation, fs_hz=8000.0), model))
    assert codes == ["evaluation_input_invalid"]


def test_segments_must_have_the_trace_length(fitted):
    _, _, evaluation = fitted
    short = (Segment("test-only", 0, 511), *evaluation.segments[1:])
    with pytest.raises(ValueError, match="one segment"):
        replace(evaluation, segments=short)


def test_missing_model_and_wrong_model(fitted):
    model, record, evaluation = fitted
    result = qualify(record, evaluation, None, "missing_torch")
    assert result["status"] == "diagnostic_only"
    assert result["reasons"] == [
        {"code": "model_unavailable", "detail": "missing_torch"},
    ]
    assert _codes(qualify(provenance_record(_card("MLP_Window")), evaluation)) == [
        "parameters_unavailable",
        "confirmation_unregistered",
        "model_unavailable",
    ]
    record["name"] = "Koopman_RKDPMU"
    result = qualify(record, evaluation, model)
    assert (result["status"], _codes(result)) == ("diagnostic_only", ["model_mismatch"])
    with pytest.raises(ValueError, match="inventoried"):
        qualify({**record, "name": "absent"}, evaluation, model)


def test_parameters_must_follow_from_the_training_split(monkeypatch):
    """A record made from altered weights is consistent but claims a false fit."""
    cls = EstimatorRegistry.get("MLP_Window")
    fit = cls._calibrate.__wrapped__

    def altered(owner, *grid):
        fitted = fit(owner, *grid)
        return replace(fitted, intercept=fitted.intercept + 0.01)

    altered.__wrapped__ = fit
    monkeypatch.setattr(cls, "_calibrate", classmethod(altered))
    model = EstimatorRegistry.build("MLP_Window")
    evaluation = _confirmation()
    record = _register(provenance_record(_card("MLP_Window"), model), evaluation)
    assert _codes(qualify(record, evaluation, model)) == ["parameters_not_reproduced"]


def _traces():
    x = np.vstack((np.full(16, 1.0), np.full(16, 2.0)))
    segments = (Segment("fake", 0, 16), Segment("fake", 16, 32))
    return Evaluation("fake", TONE_USE, FS, x, np.array([50.0, 60.0]), segments, 5)


def _fake(update):
    return SimpleNamespace(
        reset=lambda: None,
        update=lambda v, t: SimpleNamespace(**update(v, t)),
    )


@pytest.mark.parametrize(("gap", "expected"), [(1e-7, []), (5e-9, ["stub_output"])])
def test_constant_output_threshold(gap, expected):
    model = _fake(lambda v, _: {"frequency_hz": 1 + gap * v, "valid": True})
    codes = [r["code"] for r in _execution_reasons(model, _traces())]
    assert codes == expected


def test_nan_warmup_is_not_a_reset_failure():
    def update(v, t):
        warm = t > 5 / FS
        return {"frequency_hz": 50 * v if warm else np.nan, "valid": warm}

    assert _execution_reasons(_fake(update), _traces()) == []


def test_invalid_output_is_no_evidence_of_response():
    model = _fake(lambda v, _: {"frequency_hz": 50 * v, "valid": False})
    codes = [r["code"] for r in _execution_reasons(model, _traces())]
    assert codes == ["stub_output"]


def test_state_left_by_another_trace_is_found():
    """The low trace alone never triggers this leak."""
    seen = []

    def update(v, _):
        seen.append(v)
        return {"frequency_hz": 50.0 + (max(seen) > 1.5), "valid": True}

    codes = [r["code"] for r in _execution_reasons(_fake(update), _traces())]
    assert "reset_not_clean" in codes


def test_calibration_and_uses_of_each_kind():
    for card in inventory():
        row = provenance_record(card)
        calibration = row["splits"]["calibration"]
        if card["kind"] == "random_features":
            assert calibration["status"] == "not_used"
            assert "Fixed ridge penalty 1e-05" in calibration["reason"]
            assert row["permitted_uses"] == ["diagnostic", TONE_USE]
        else:
            assert calibration is None
            assert row["permitted_uses"] == ["diagnostic"]


def test_pi_gru_candidate_scripts_are_cited_as_unverified():
    record = provenance_record(_card("PI_GRU"))
    assert record["preprocessing"]["status"] == "unverified"
    assert record["splits"]["train"] is None
    assert record["candidate_training"] == list(PI_GRU_CANDIDATES)
    expected = {
        "legacy_sgsma/pigru_train.py": (
            "SEED = 42",
            "WINDOW_LEN = 100 ",
            "f0 = np.random.uniform(55.0, 65.0)",
            "v_norm = v / (rms * 1.414 * agc_error)",
            "PIDRE_Model(hidden_dim=128, num_layers=2)",
        ),
        "legacy_sgsma/train_pigru.py": (
            "SEED = 42",
            "signals = get_test_signals()",
            "TRAIN_SPLIT = 0.8 ",
            "np.random.shuffle(indices)",
            "agc = FastRMS_Normalizer()",
            "hidden_dim=64",
        ),
    }
    assert {c["script"] for c in PI_GRU_CANDIDATES} == expected.keys()
    for candidate in PI_GRU_CANDIDATES:
        assert candidate["status"] == "unverified"
        path = Path(candidate["script"])
        if not path.is_file():
            pytest.skip("Legacy scripts absent")
        text = path.read_text(encoding="utf8")
        assert hashlib.sha256(text.encode("utf8")).hexdigest() == candidate["sha256"]
        assert 'MODEL_PATH = "pi_gru_pmu.pt"' in text
        for line in expected[candidate["script"]]:
            assert line in text


PINNED = "legacy_sgsma/pi_gru_pmu.pt"


@pytest.fixture
def loaded_pi_gru():
    pytest.importorskip("torch")
    if not Path(PINNED).is_file():
        pytest.skip("Local checkpoint absent")
    return audit.prepare_checkpoint(Path(PINNED))


def test_forged_pi_gru_record_is_refused(loaded_pi_gru):
    model, info = loaded_pi_gru
    evaluation = _confirmation()
    honest = provenance_record(_card("PI_GRU"), model, info)
    base = [
        "preprocessing_unverified",
        "training_split_unknown",
        "use_not_permitted",
        "confirmation_unregistered",
    ]
    assert _codes(qualify(honest, evaluation, model)) == base
    forged = _register(honest, evaluation)
    forged["preprocessing"]["status"] = "fixed"
    forged["splits"]["train"] = {}
    forged["permitted_uses"].append(TONE_USE)
    result = qualify(forged, evaluation, model)
    assert result["status"] == "diagnostic_only"
    assert _codes(result) == [
        "preprocessing_unverified",
        "record_altered",
        "preprocessing_changed",
        "training_split_unknown",
        "record_altered",
        "split_malformed",
        "use_not_permitted",
    ]


def test_pi_gru_tuning_grid_matches_checkpoint_architecture():
    """The advertised grid must not contain dimensions incompatible with weights."""
    spec = EstimatorRegistry.get("PI_GRU").tuning_spec()
    grid = next(p.values for p in spec.params if p.name == "hidden_dim")
    assert grid == [128]
    descriptor = EstimatorRegistry.get("PI_GRU").descriptor()
    assert next(
        p["values"] for p in descriptor["tuning_params"] if p["name"] == "hidden_dim"
    ) == [128]


def test_pi_gru_checkpoint_builds_with_supported_dimension(loaded_pi_gru):
    config = {"weights_path": PINNED}
    estimator = EstimatorRegistry.build("PI_GRU", {**config, "hidden_dim": 128})
    assert estimator.is_valid


@pytest.mark.parametrize("hidden", [32, 64, 256])
def test_pi_gru_direct_override_rejects_incompatible_dimension(loaded_pi_gru, hidden):
    with pytest.raises(RuntimeError, match="size mismatch"):
        EstimatorRegistry.build(
            "PI_GRU",
            {"weights_path": PINNED, "hidden_dim": hidden},
        )


def test_koopman_noise_errors_are_visible():
    """Characterization of the numerical reference on the published 30 dB tones."""
    score = score_tones(
        EstimatorRegistry.build("Koopman_RKDPMU"),
        heldout_tones()["30dB"],
    )
    assert (score["valid"], score["traces"]) == (62, 64)
    assert score["rmse_hz"] == pytest.approx(5.07, abs=0.01)
    assert score["max_abs_hz"] == pytest.approx(39.8, abs=0.05)
