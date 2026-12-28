"""Versioned training provenance and the accuracy gate for learned estimators.

The gate decides whether a result may be labelled as accuracy evidence. It never
hides a method: every refusal is returned as a list of coded reasons.

Only the calibration and confirmation splits come from the record. Every other
field is derived again from the inventory and the live model, and must match.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import re
from typing import Any

import numpy as np
from numpy.typing import NDArray

from openfreqbench.application.identity import digest
from openfreqbench.application.model_inventory import (
    _corpus,
    array_identity,
    calibration_digest,
    contains_frame,
    inventory,
    validate_learned_evidence,
    weight_identity,
)
from openfreqbench.estimators.monophasic.f4_data_driven._learning import (
    CORPUS_SEED,
    N_TRAIN,
    RIDGE,
)
from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.profiling.run_manifest import git_state

SCHEMA = "ofb-model-provenance-v1"
TONE_USE = "synthetic-stationary-tone"
HOLDOUT_SEED = 197042
AUDIT_SEED = 231420
AUDIT_TONES = (57, 60, 63)
# Evaluation and training draw frequencies from continuous ranges. Agreement this
# close identifies a reused tone, whatever its phase, offset or noise.
SAME_TONE_HZ = 1e-6
Row = dict[str, Any]


def stimulus(hz: int, count: int, seed: int = AUDIT_SEED) -> NDArray[np.float64]:
    """An evaluation-only phase draw shared across all three audit frequencies."""
    phase = np.random.Generator(np.random.PCG64(seed)).uniform(-np.pi, np.pi)
    return np.asarray(
        np.cos(2 * np.pi * hz * np.arange(count, dtype=np.float64) / 10_000 + phase),
        dtype=np.float64,
    )


@lru_cache(maxsize=1)
def _revision() -> Row | None:
    """Checkout commit, or None for an installed wheel."""
    return git_state(Path(__file__).resolve().parents[3])


@dataclass(frozen=True)
class Segment:
    """Half-open sample range of a named source recording."""

    recording: str
    start: int
    stop: int

    def __post_init__(self) -> None:
        if not self.recording.strip() or not 0 <= self.start < self.stop:
            raise ValueError("Expected a named recording and a nonempty sample range")

    def overlaps(self, other: Segment) -> bool:
        return self.recording == other.recording and max(self.start, other.start) < min(
            self.stop,
            other.stop,
        )


@dataclass(frozen=True, eq=False)
class Evaluation:
    """Stationary traces offered as evidence, one reference frequency per trace.

    Segments locate each trace in its source recording. An empty tuple means that
    the origin is undeclared, which the gate refuses.
    """

    split_id: str
    use: str
    fs_hz: float
    voltages: NDArray[np.float64]
    reference_hz: NDArray[np.float64]
    segments: tuple[Segment, ...] = ()
    seed: int | None = None

    def __post_init__(self) -> None:
        x = np.array(self.voltages, dtype=np.float64)
        hz = np.array(self.reference_hz, dtype=np.float64)
        if x.ndim != 2 or hz.shape != x.shape[:1] or not x.size:
            raise ValueError("Expected traces x samples and one reference per trace")
        if not np.isfinite(x).all() or not np.isfinite(hz).all():
            raise ValueError("Expected finite evaluation inputs")
        if self.segments and (
            len(self.segments) != len(x)
            or any(s.stop - s.start != x.shape[1] for s in self.segments)
        ):
            raise ValueError("Expected one segment of the trace length per trace")
        if self.seed is not None and (type(self.seed) is not int or self.seed < 0):
            raise ValueError("Expected a nonnegative integer seed or None")
        for name, value in (("voltages", x), ("reference_hz", hz)):
            value.setflags(write=False)
            object.__setattr__(self, name, value)

    @property
    def sha256(self) -> str:
        """Same convention as the calibration digest: voltage and frequency."""
        arrays = {"voltage": self.voltages, "frequency_hz": self.reference_hz}
        return str(array_identity(arrays)["sha256"])


def provenance_record(
    card: Row,
    model: Any | None = None,
    checkpoint: Row | None = None,
) -> Row:
    """Describe one inventory card, with the parameters of a constructed model.

    Fields that the repository cannot establish are null and carry a status.
    No confirmation split is registered for any model in the inventory.
    """
    kind = card["kind"]
    config = dict(card["default_config"])
    stride = card.get("features", {}).get("stride")
    if model is not None:
        config = {k: v for k, v in model._config.items() if k != "weights_path"}
        stride = getattr(model, "_stride", None)
    preprocessing: Row = {
        "status": "unverified" if kind == "checkpoint" else "fixed",
        "config": config,
        "stride": stride,
        "scaling": card["scaling"],
        "features": card.get("features", {}).get("readout"),
    }
    preprocessing["sha256"] = digest(preprocessing)

    parameters: Row = {"status": "none", "sha256": None}
    if kind != "numerical":
        parameters["status"] = "unavailable"
        if model is not None:
            try:
                identity = weight_identity(model)
            except ValueError as exc:
                parameters["reason"] = str(exc)
            else:
                state = "fitted" if kind == "random_features" else "loaded"
                parameters = {"status": state, **identity}

    weights: Row = {
        "status": "no_weights_file",
        "sha256": None,
        "reason": (
            "Readout fitted in memory from the synthetic corpus"
            if kind == "random_features"
            else "Solved in each window without trained parameters"
        ),
    }
    if kind == "checkpoint":
        info = checkpoint or {}
        available = info.get("status") == "available"
        weights = {
            "status": "verified" if available else "unavailable",
            "sha256": info.get("weights_sha256"),
            "expected_sha256": card["expected_checkpoint_sha256"],
            "reason": None if available else info.get("reason") or "not_inspected",
        }

    train: Row | None = None
    calibration: Row | None = None
    if kind == "random_features":
        calibration = {
            "status": "not_used",
            "reason": f"Fixed ridge penalty {RIDGE:g}. No setting is selected on data",
        }
        fs, length = float(config["fs"]), int(config["window_size"])
        train = {
            "id": f"{card['split']['dataset']}/{CORPUS_SEED}",
            "sha256": calibration_digest(fs, length),
            "traces": N_TRAIN,
            # The generated frames are stored as consecutive rows of one recording.
            "segments": [
                [f"{card['split']['dataset']}/{CORPUS_SEED}", 0, N_TRAIN * length],
            ],
        }
    return {
        "schema": SCHEMA,
        "name": card["name"],
        "model_id": card["model_id"],
        "kind": kind,
        "learned": kind != "numerical",
        "architecture": {
            "name": card["architecture"],
            "dimensions": card["dimensions"],
            "encoder": card["encoder"],
            "backend": card["backend"],
        },
        "preprocessing": preprocessing,
        "parameters": parameters,
        "weights": weights,
        "code": {"sha256": digest(card["source_sha256"])},
        # Informative. The gate compares source hashes, not commits.
        "revision": _revision(),
        "splits": {"train": train, "calibration": calibration, "confirmation": None},
        "permitted_uses": (
            ["diagnostic", TONE_USE] if kind == "random_features" else ["diagnostic"]
        ),
        "license": card["license"],
        "candidate_training": card.get("candidate_training", []),
        "unknowns": card["unknowns"],
    }


def deliver(model: Any, voltage: NDArray[np.float64], fs: float) -> NDArray[np.float64]:
    """Return n x 2 frequency and validity from the streaming interface."""
    output = np.empty((len(voltage), 2), dtype=np.float64)
    for i, z in enumerate(voltage):
        item = model.update(float(z), i / fs)
        output[i] = item.frequency_hz, item.valid
    return output


def _reason(code: str, detail: str) -> Row:
    return {"code": code, "detail": detail}


def _block(record: Row, name: str) -> Row:
    value = record.get(name)
    return value if isinstance(value, dict) else {}


def _same(a: Any, b: Any) -> bool:
    """Compare two record fields by their canonical JSON form."""
    try:
        return digest(a) == digest(b)
    except (TypeError, ValueError):
        return False


def _split_problem(split: Any, *, segments: bool) -> str | None:
    """Explain why a registered split does not identify any data."""
    if not isinstance(split, dict):
        return "not a mapping"
    name, sha = split.get("id"), split.get("sha256")
    if not isinstance(name, str) or not name.strip():
        return "empty identifier"
    if not isinstance(sha, str) or not re.fullmatch("[0-9a-f]{64}", sha):
        return "malformed SHA-256"
    if segments:
        try:
            if not [Segment(*s) for s in split["segments"]]:
                return "no segments"
        except (KeyError, TypeError, ValueError, AttributeError):
            return "malformed segments"
    return None


def _record_reasons(record: Row, live: Row, has_model: bool) -> list[Row]:
    """Require every derived field of the record to match its live value."""
    reasons = []
    coded = ("preprocessing", "parameters", "code")
    # Without a model there is nothing to compare its configuration with.
    skipped = {"splits", "revision", *(() if has_model else coded[:2])}
    if _block(record, "weights").get("status") == "unavailable":
        # The live model does not know why its file was refused.
        skipped.add("weights")
    for part in sorted((record.keys() | live.keys()) - skipped):
        if part in record and part in live and _same(record[part], live[part]):
            continue
        detail = f"The {part} field differs from the inventory and the live model"
        code = f"{part}_changed" if part in coded else "record_altered"
        reasons.append(_reason(code, detail))
    return reasons


def _split_reasons(
    record: Row,
    live: Row,
    evaluation: Evaluation,
    has_model: bool,
) -> list[Row]:
    reasons: list[Row] = []
    splits = record.get("splits")
    if not isinstance(splits, dict) or splits.keys() != live["splits"].keys():
        return [_reason("record_altered", "The splits field lacks its three roles")]
    train = live["splits"]["train"]
    if train is None:
        reasons.append(
            _reason("training_split_unknown", "No identified training inputs"),
        )
    if has_model and not _same(splits["train"], train):
        detail = "The training split differs from the regenerated training inputs"
        reasons.append(_reason("record_altered", detail))
    if not evaluation.segments:
        detail = "The evaluation does not locate its recordings"
        reasons.append(_reason("segments_undeclared", detail))

    # A registered calibration split adds restrictions. It can never lift one.
    calibration = splits["calibration"]
    if _same(calibration, live["splits"]["calibration"]):
        calibration = None
    confirmation = splits["confirmation"]
    checked = (
        ("train", splits["train"], True),
        ("calibration", calibration, True),
        ("confirmation", confirmation, False),
    )
    malformed = set()
    for role, split, needs_segments in checked:
        # An absent split has its own reason, except where the inventory has one.
        if split is None and _same(splits[role], live["splits"][role]):
            continue
        problem = _split_problem(split, segments=needs_segments)
        if problem:
            malformed.add(role)
            reasons.append(_reason("split_malformed", f"{role}: {problem}"))
    for role, split in (("train", train), ("calibration", calibration)):
        if not isinstance(split, dict):
            continue
        if split.get("sha256") == evaluation.sha256:
            detail = f"The evaluation has the content of the {role} split"
            reasons.append(_reason("split_reused", detail))
        # The training segments come from the live model, never from the record.
        if role == "calibration" and role in malformed:
            continue
        known = [Segment(*s) for s in split["segments"]]
        if any(a.overlaps(b) for a in known for b in evaluation.segments):
            detail = f"Shares recording samples with the {role} split"
            reasons.append(_reason("segment_overlap", detail))
    if evaluation.use not in live["permitted_uses"]:
        reasons.append(_reason("use_not_permitted", evaluation.use))
    if confirmation is None:
        detail = "No confirmation split is registered"
        reasons.append(_reason("confirmation_unregistered", detail))
    elif "confirmation" not in malformed and (
        confirmation["id"],
        confirmation["sha256"],
    ) != (evaluation.split_id, evaluation.sha256):
        detail = "Inputs differ from the registered split"
        reasons.append(_reason("confirmation_mismatch", detail))
    return reasons


def _shares_tone(evaluation: Evaluation, known: NDArray[np.float64]) -> bool:
    gaps = np.abs(evaluation.reference_hz[:, None] - known)
    return bool(gaps.min() <= SAME_TONE_HZ)


def _overlap_reasons(live: Row, evaluation: Evaluation) -> list[Row]:
    """Search for regenerated training frames, whatever the evaluator declares."""
    if live["kind"] != "random_features":
        return []
    config = live["preprocessing"]["config"]
    window = int(config["window_size"])
    if evaluation.fs_hz != config["fs"] or evaluation.voltages.shape[1] < window:
        detail = "Sampling rate or trace length does not fit the model window"
        return [_reason("evaluation_input_invalid", detail)]
    checks: tuple[tuple[str, Row], ...] = (
        ("seed_overlap", {"evaluation_seed": evaluation.seed}),
        ("waveform_overlap", {"voltages": evaluation.voltages}),
    )
    reasons = []
    for code, arguments in checks:
        try:
            validate_learned_evidence(
                live["name"],
                fs=evaluation.fs_hz,
                window_samples=window,
                **arguments,
            )
        except ValueError as exc:
            reasons.append(_reason(code, str(exc)))
    _, hz = _corpus(evaluation.fs_hz, window)
    if _shares_tone(evaluation, hz):
        detail = "A reference frequency equals that of a training tone"
        reasons.append(_reason("training_tone_reused", detail))
    return reasons


def _published_reasons(evaluation: Evaluation) -> list[Row]:
    """Refuse the #197 holdout and the audit stimuli, whose results are public."""
    reasons = []
    found = []
    if evaluation.seed is None:
        detail = "Without a seed, reuse of published or training draws is unchecked"
        reasons.append(_reason("seed_undeclared", detail))
    elif evaluation.seed in (HOLDOUT_SEED, AUDIT_SEED):
        found.append("the seed")
    # Shorter evaluations are compared on their own length.
    length = min(512, evaluation.voltages.shape[1])
    holdout = heldout_tones()
    frames = np.vstack(
        [
            *(case.voltages[:, :length] for case in holdout.values()),
            *(stimulus(hz, length)[None, :] for hz in AUDIT_TONES),
        ],
    )
    frames /= np.max(np.abs(frames), axis=1, keepdims=True)
    if contains_frame(frames, evaluation.voltages):
        found.append("a waveform")
    if _shares_tone(evaluation, holdout["clean"].reference_hz):
        found.append("a reference frequency")
    if found:
        detail = f"Published data share {', '.join(found)} with the evaluation"
        reasons.append(_reason("published_data", detail))
    return reasons


def _refit_reasons(model: Any) -> list[Row]:
    """Repeat the uncached fit, so that the training split describes these arrays."""
    again = type(model)._calibrate.__wrapped__(
        type(model),
        model._fs,
        model._length,
        model._stride,
    )
    fitted = model._model
    pairs = zip(
        (*again.encoder, again.readout, np.asarray(again.intercept)),
        (*fitted.encoder, fitted.readout, np.asarray(fitted.intercept)),
        strict=True,
    )
    if all(np.allclose(a, b, rtol=1e-6, atol=1e-9) for a, b in pairs):
        return []
    detail = "Fitting the recorded training split again gives other parameters"
    return [_reason("parameters_not_reproduced", detail)]


def _execution_reasons(model: Any, evaluation: Evaluation) -> list[Row]:
    """Check reset and output on the traces with the lowest and highest reference."""
    low = evaluation.voltages[int(np.argmin(evaluation.reference_hz))]
    high = evaluation.voltages[int(np.argmax(evaluation.reference_hz))]
    fs = evaluation.fs_hz
    if np.ptp(evaluation.reference_hz) <= 0:
        detail = "Two reference frequencies are needed to recognize a constant output"
        return [{"code": "evaluation_input_invalid", "detail": detail}]
    try:
        model.reset()
        first = deliver(model, low, fs)
        # Leave the model in the middle of another trace before the second reset.
        deliver(model, high[: 3 * len(high) // 4], fs)
        model.reset()
        second = deliver(model, low, fs)
        model.reset()
        other = deliver(model, high, fs)
    except Exception as exc:  # The gate records any failure of the model.
        return [{"code": "execution_failed", "detail": f"{type(exc).__name__}: {exc}"}]
    reasons = []
    if not np.array_equal(first, second, equal_nan=True):
        detail = "Output or mask depends on samples delivered before reset"
        reasons.append({"code": "reset_not_clean", "detail": detail})
    measured = [out[out[:, 1] == 1, 0] for out in (first, other)]
    if not all(m.size and np.isfinite(m).all() for m in measured):
        detail = "No finite valid output on a trace"
        reasons.append({"code": "stub_output", "detail": detail})
    elif abs(measured[0][-1] - measured[1][-1]) <= 1e-8:
        detail = "Constant output across distinct reference frequencies"
        reasons.append({"code": "stub_output", "detail": detail})
    return reasons


def _is_registered(model: Any, card: Row) -> bool:
    """The verified checkpoint loader returns a subclass. A fit must be exact."""
    cls = EstimatorRegistry.get(card["name"])
    return (
        isinstance(model, cls) if card["kind"] == "checkpoint" else type(model) is cls
    )


def qualify(
    record: Row,
    evaluation: Evaluation,
    model: Any | None = None,
    unavailable: str | None = None,
) -> Row:
    """Return the accuracy status of one learned model with every refusal reason.

    The status covers eligibility only. It says nothing about the size of the error.
    """
    if record.get("schema") != SCHEMA:
        raise ValueError("Unsupported provenance schema")
    result: Row = {
        "status": "diagnostic_only",
        "evaluation": {
            "id": evaluation.split_id,
            "sha256": evaluation.sha256,
            "use": evaluation.use,
        },
        "reasons": [],
    }
    reasons = result["reasons"]
    card = next((c for c in inventory() if c["name"] == record.get("name")), None)
    if card is None:
        raise ValueError("The record does not name an inventoried model")
    if model is not None and not _is_registered(model, card):
        detail = f"The supplied model is not the registered {card['name']}"
        reasons.append(_reason("model_mismatch", detail))
        return result
    if card["kind"] == "numerical":
        detail = "Numerical method without trained parameters. The gate does not apply"
        result["status"] = "not_applicable"
        reasons.append(_reason("not_a_learned_model", detail))
        return result

    execution = [] if model is None else _execution_reasons(model, evaluation)
    # Derive after execution so that a model that adapts online is also refused.
    weights = _block(record, "weights")
    checkpoint = None
    if weights.get("status") == "verified":
        checkpoint = {
            "status": "available",
            "weights_sha256": card.get("expected_checkpoint_sha256"),
        }
    live = provenance_record(card, model, checkpoint)
    parameters = [_block(r, "parameters").get("sha256") for r in (record, live)]
    if weights.get("status") == "unavailable":
        detail = str(weights.get("reason"))
        reasons.append(_reason("weights_unavailable", detail))
    elif parameters[0] is None or (model is not None and parameters[1] is None):
        detail = "No parameter identity"
        reasons.append(_reason("parameters_unavailable", detail))
    if live["preprocessing"]["status"] != "fixed":
        detail = "Training preprocessing and input scaling are not verified"
        reasons.append(_reason("preprocessing_unverified", detail))
    reasons += _record_reasons(record, live, model is not None)
    reasons += _split_reasons(record, live, evaluation, model is not None)
    reasons += _overlap_reasons(live, evaluation)
    reasons += _published_reasons(evaluation)
    if model is None:
        detail = unavailable or "No constructed model was supplied"
        reasons.append(_reason("model_unavailable", detail))
        return result
    reasons += execution
    if card["kind"] == "random_features":
        reasons += _refit_reasons(model)
    if not reasons:
        result["status"] = "accuracy_qualified"
    return result


def heldout_tones(samples: int = 512, fs: float = 10_000.0) -> dict[str, Evaluation]:
    """Rebuild the clean and 30 dB holdout published with #197.

    Those scores are already public, so this split is diagnostic. The gate refuses
    it as a confirmation set.
    """
    rng = np.random.default_rng(HOLDOUT_SEED)
    hz = rng.uniform(40.0, 80.0, 64)
    phase = rng.uniform(-np.pi, np.pi, (len(hz), 1))
    amplitude = rng.uniform(0.2, 1.8, (len(hz), 1))
    x = np.sin(2 * np.pi * hz[:, None] * np.arange(samples) / fs + phase)
    noise = rng.normal(size=x.shape) / np.sqrt(2 * 10**3)
    cases = {"clean": amplitude * x, "30dB": amplitude * (x + noise)}
    result = {}
    for name, voltages in cases.items():
        split = f"synthetic_sine_holdout/{HOLDOUT_SEED}/{name}"
        rows = (Segment(split, i * samples, (i + 1) * samples) for i in range(len(hz)))
        result[name] = Evaluation(
            split_id=split,
            use=TONE_USE,
            fs_hz=fs,
            voltages=voltages,
            reference_hz=hz,
            segments=tuple(rows),
            seed=HOLDOUT_SEED,
        )
    return result


def score_tones(model: Any, evaluation: Evaluation) -> Row:
    """Summarize the last output of each trace, keeping invalid traces in the count."""
    errors = []
    for voltage, hz in zip(evaluation.voltages, evaluation.reference_hz, strict=True):
        model.reset()
        frequency, valid = deliver(model, voltage, evaluation.fs_hz)[-1]
        if valid and np.isfinite(frequency):
            errors.append(frequency - hz)
    e = np.asarray(errors)
    return {
        "split": evaluation.split_id,
        "sha256": evaluation.sha256,
        "traces": len(evaluation.voltages),
        "valid": len(errors),
        "bias_hz": float(e.mean()) if errors else None,
        "rmse_hz": float(np.sqrt(np.mean(e**2))) if errors else None,
        "max_abs_hz": float(np.max(np.abs(e))) if errors else None,
    }
