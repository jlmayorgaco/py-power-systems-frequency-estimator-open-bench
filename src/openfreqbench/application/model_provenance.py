"""Versioned training provenance and the accuracy gate for learned estimators.

The gate decides whether a result may be labelled as accuracy evidence. It never
hides a method: every refusal is returned as a list of coded reasons.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from openfreqbench.application.identity import digest
from openfreqbench.application.model_inventory import (
    array_identity,
    calibration_digest,
    inventory,
    validate_learned_evidence,
    weight_identity,
)
from openfreqbench.estimators.monophasic.f4_data_driven._learning import (
    CORPUS_SEED,
    N_TRAIN,
)

SCHEMA = "ofb-model-provenance-v1"
TONE_USE = "synthetic-stationary-tone"
HOLDOUT_SEED = 197042
Row = dict[str, Any]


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
        "status": "unknown" if kind == "checkpoint" else "fixed",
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
    if kind == "random_features":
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
        "splits": {"train": train, "calibration": None, "confirmation": None},
        "permitted_uses": (
            ["diagnostic", TONE_USE] if kind == "random_features" else ["diagnostic"]
        ),
        "license": card["license"],
        "unknowns": card["unknowns"],
    }


def deliver(model: Any, voltage: NDArray[np.float64], fs: float) -> NDArray[np.float64]:
    """Return n x 2 frequency and validity from the streaming interface."""
    output = np.empty((len(voltage), 2), dtype=np.float64)
    for i, z in enumerate(voltage):
        item = model.update(float(z), i / fs)
        output[i] = item.frequency_hz, item.valid
    return output


def _split_reasons(record: Row, evaluation: Evaluation) -> list[Row]:
    reasons: list[Row] = []

    def reject(code: str, detail: str) -> None:
        reasons.append({"code": code, "detail": detail})

    splits = record["splits"]
    if splits["train"] is None:
        reject("training_split_unknown", "No identified training inputs")
    if not evaluation.segments:
        reject("segments_undeclared", "The evaluation does not locate its recordings")
    for role in ("train", "calibration"):
        known = [Segment(*s) for s in (splits[role] or {}).get("segments", [])]
        if any(a.overlaps(b) for a in known for b in evaluation.segments):
            reject("segment_overlap", f"Shares recording samples with the {role} split")
    if evaluation.use not in record["permitted_uses"]:
        reject("use_not_permitted", evaluation.use)
    confirmation = splits["confirmation"]
    if confirmation is None:
        reject("confirmation_unregistered", "No confirmation split is registered")
    elif (confirmation["id"], confirmation["sha256"]) != (
        evaluation.split_id,
        evaluation.sha256,
    ):
        reject("confirmation_mismatch", "Inputs differ from the registered split")
    return reasons


def _overlap_reasons(record: Row, evaluation: Evaluation) -> list[Row]:
    """Search for regenerated training frames, whatever the evaluator declares."""
    if record["kind"] != "random_features":
        return []
    config = record["preprocessing"]["config"]
    window = int(config["window_size"])
    if evaluation.fs_hz != config["fs"] or evaluation.voltages.shape[1] < window:
        detail = "Sampling rate or trace length does not fit the model window"
        return [{"code": "evaluation_input_invalid", "detail": detail}]
    checks: tuple[tuple[str, Row], ...] = (
        ("seed_overlap", {"evaluation_seed": evaluation.seed}),
        ("waveform_overlap", {"voltages": evaluation.voltages}),
    )
    reasons = []
    for code, arguments in checks:
        try:
            validate_learned_evidence(
                record["name"],
                fs=evaluation.fs_hz,
                window_samples=window,
                **arguments,
            )
        except ValueError as exc:
            reasons.append({"code": code, "detail": str(exc)})
    return reasons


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
    except (ValueError, RuntimeError, ArithmeticError, np.linalg.LinAlgError) as exc:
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
    if not record["learned"]:
        detail = "Numerical method without trained parameters. The gate does not apply"
        result.update(
            status="not_applicable",
            reasons=[{"code": "not_a_learned_model", "detail": detail}],
        )
        return result
    reasons = result["reasons"]
    if record["weights"]["status"] == "unavailable":
        detail = record["weights"]["reason"]
        reasons.append({"code": "weights_unavailable", "detail": detail})
    elif record["parameters"]["sha256"] is None:
        detail = "The record has no parameter identity"
        reasons.append({"code": "parameters_unavailable", "detail": detail})
    if record["preprocessing"]["status"] != "fixed":
        detail = "Training preprocessing and input scaling are not established"
        reasons.append({"code": "preprocessing_unknown", "detail": detail})
    reasons += _split_reasons(record, evaluation)
    reasons += _overlap_reasons(record, evaluation)
    if model is None:
        detail = unavailable or "No constructed model was supplied"
        reasons.append({"code": "model_unavailable", "detail": detail})
        return result
    reasons += _execution_reasons(model, evaluation)
    # Compare after execution so that a model that adapts online is also refused.
    card = next(c for c in inventory() if c["name"] == record["name"])
    live = provenance_record(card, model)
    for part in ("preprocessing", "parameters", "code"):
        if live[part]["sha256"] != record[part]["sha256"]:
            detail = f"The executed {part} identity differs from the record"
            reasons.append({"code": f"{part}_changed", "detail": detail})
    if not reasons:
        result["status"] = "accuracy_qualified"
    return result


def heldout_tones(samples: int = 512, fs: float = 10_000.0) -> dict[str, Evaluation]:
    """Rebuild the clean and 30 dB holdout published with #197.

    Those scores are already public, so this split is diagnostic. It cannot serve
    as an unseen confirmation set.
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
