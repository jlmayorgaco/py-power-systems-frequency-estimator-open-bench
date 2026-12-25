"""Inspect built-in models without turning diagnostic predictions into scores."""

from __future__ import annotations

from collections.abc import Callable
from copy import copy
from functools import partial
import hashlib
from pathlib import Path
import platform
from time import perf_counter_ns
import tracemalloc
from typing import Any

import numpy as np
from numpy.typing import NDArray

from openfreqbench._version import __version__
from openfreqbench.application.checkpoint_probe import prepare_checkpoint
from openfreqbench.application.model_inventory import (
    array_identity,
    inventory,
    validate_learned_evidence,
    weight_identity,
)
from openfreqbench.application.model_provenance import (
    AUDIT_SEED,
    AUDIT_TONES,
    Evaluation,
    deliver,
    heldout_tones,
    provenance_record,
    qualify,
    score_tones,
    stimulus,
)
from openfreqbench.estimators.registry import EstimatorRegistry

FS = 10_000
TONES = AUDIT_TONES
SEED = AUDIT_SEED
Row = dict[str, Any]


def _digest(values: NDArray[Any]) -> str:
    return hashlib.sha256(values.astype("<f8").tobytes()).hexdigest()


def _deliver(
    model: Any,
    voltage: NDArray[np.float64],
) -> tuple[NDArray[np.float64], int]:
    outputs = np.empty((len(voltage), 2), dtype=np.float64)
    start = perf_counter_ns()
    for i, z in enumerate(voltage):
        item = model.update(float(z), i / FS)
        outputs[i] = item.frequency_hz, item.valid
    elapsed = perf_counter_ns() - start
    return outputs, elapsed


def _failure(stage: str, exc: Exception) -> Row:
    return {"stage": stage, "type": type(exc).__name__, "message": str(exc)}


def _probe(model: Any, card: Row, seed: int) -> tuple[list[Row], float]:
    window = int(card["window_samples"])
    count = window + max(32, 2 * int(card["hop_samples"]))
    probes: list[Row] = []
    elapsed = 0
    for hz in TONES:
        v = stimulus(hz, count, seed)
        if card["kind"] == "random_features":
            validate_learned_evidence(
                card["name"],
                evaluation_seed=seed,
                voltages=v,
                window_samples=window,
            )
        if probes:
            model.reset()
        output, duration = _deliver(model, v)
        elapsed += duration
        valid = np.flatnonzero(output[:, 1])
        if not valid.size or not np.isfinite(output[valid, 0]).all():
            raise ValueError("No usable finite output on a tone")
        if valid[0] < window - 1:
            raise ValueError("Valid output before the declared input window")
        if hz == 60:
            prefix = window + 8
            variant = v.copy()
            variant[prefix:] *= -1
            model.reset()
            other, _ = _deliver(model, variant)
            if not np.array_equal(output[:prefix], other[:prefix], equal_nan=True):
                raise ValueError("Output or mask changed before the altered suffix")
        probes.append(
            dict(
                tone_hz=hz,
                n=count,
                first_valid=int(valid[0]),
                valid=int(valid.size),
                last_hz=float(output[valid[-1], 0]),
                input_sha256=_digest(v),
                output_mask_sha256=_digest(output),
            ),
        )
    if np.ptp([row["last_hz"] for row in probes]) <= 1e-8:
        raise ValueError("Constant output across distinct input frequencies")
    return probes, elapsed / (len(TONES) * count * 1000)


def _inspect(card: Row, weights: Path | None, seed: int, output: Path) -> Row:
    name = card["name"]
    row = dict(
        card,
        status="unavailable",
        reason=None,
        track="streaming",
        preparation_ms=None,
        inference_us_per_sample=None,
        accuracy_evidence=False,
        failures=[],
    )
    if card["future_samples"] != 0:
        row.update(
            track="offline_or_unknown",
            reason="Excluded from the streaming track",
        )
        return row
    if EstimatorRegistry.is_scaffold(name):
        row["reason"] = "Scaffold excluded from streaming"
        return row
    model: Any
    started = perf_counter_ns()
    try:
        if card["kind"] == "checkpoint":
            model, check = prepare_checkpoint(weights)
            row["checkpoint"] = check
            row["versions"]["torch"] = check["torch_version"]
            if model is None:
                row["reason"] = check["reason"]
                row["preparation_ms"] = (perf_counter_ns() - started) / 1e6
                return row
        else:
            model = EstimatorRegistry.build(name)
        row["preparation_ms"] = (perf_counter_ns() - started) / 1e6
        if card["kind"] in {"random_features", "checkpoint"}:
            row["weight_identity"] = weight_identity(model)
        probes, cost = _probe(model, card, seed)
    except Exception as exc:  # One failing model must not hide the others.
        row["reason"] = str(exc) or type(exc).__name__
        row["failures"].append(_failure("inspection", exc))
        return row
    if card["kind"] == "random_features":
        params = model._model
        filename = f"{name}.npz"
        path = output / filename
        np.savez(
            path,
            **{f"encoder.{i}": a for i, a in enumerate(params.encoder)},
            readout=params.readout,
            intercept=np.asarray(params.intercept),
        )
        row["archive"] = dict(
            file=filename,
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        )
        read_fitted_arrays(output, row)
    row.update(
        status="available",
        probes=probes,
        inference_us_per_sample=cost,
        prefix_samples=int(card["window_samples"]) + 8,
    )
    return row


def _peak_bytes(run: Callable[[], Any]) -> tuple[Any, int | None]:
    """Peak Python and NumPy allocations of one call, outside every timed pass."""
    if tracemalloc.is_tracing():
        return run(), None
    tracemalloc.start()
    try:
        value = run()
        return value, tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def _memory(row: Row, model: Any, voltage: NDArray[np.float64]) -> Row:
    """Report parameter storage, an uncached fit and one stream separately."""
    memory: Row = {"parameter_bytes": None, "fit_peak_bytes": None}
    if row["kind"] == "random_features":
        fitted = model._model
        memory["parameter_bytes"] = 8 + sum(
            a.nbytes for a in (*fitted.encoder, fitted.readout)
        )
        # The cached result would hide both the cost and a change in the fit.
        fit = type(model)._calibrate.__wrapped__
        again, memory["fit_peak_bytes"] = _peak_bytes(
            lambda: fit(type(model), model._fs, model._length, model._stride),
        )
        refitted = copy(model)
        refitted._model = again
        memory["refit_identical"] = weight_identity(refitted) == weight_identity(model)
    model.reset()
    _, memory["stream_peak_bytes"] = _peak_bytes(lambda: deliver(model, voltage, FS))
    return memory


def _assess(row: Row, weights: Path | None, tones: dict[str, Evaluation]) -> None:
    """Attach provenance, eligibility, memory and held-out errors to an audited row.

    A failure is recorded with its stage. The remaining stages and models still run.
    """

    def attempt(stage: str, run: Callable[[], Any]) -> Any:
        try:
            return run()
        except Exception as exc:
            row["failures"].append(_failure(stage, exc))
            return None

    def build() -> Any:
        if row["kind"] == "checkpoint":
            return prepare_checkpoint(weights)[0]
        return EstimatorRegistry.build(row["name"])

    checkpoint = row.get("checkpoint")
    model = attempt("construction", build) if row["status"] == "available" else None
    record = attempt("provenance", lambda: provenance_record(row, model, checkpoint))
    if record is None:
        record = provenance_record(row, None, checkpoint)
    check = attempt(
        "eligibility",
        lambda: qualify(record, tones["clean"], model, row["reason"]),
    )
    if check is None:
        failure = row["failures"][-1]
        detail = f"{failure['type']}: {failure['message']}"
        reasons = [{"code": "execution_failed", "detail": detail}]
        check = {"status": "diagnostic_only", "evaluation": None, "reasons": reasons}
    row.update(provenance=record, qualification=check, memory=None, heldout=None)
    # Checkpoints have no training split, so a held-out error would be misleading.
    if model is None or row["kind"] == "checkpoint":
        return
    scores = {
        name: attempt(f"heldout/{name}", partial(score_tones, model, case))
        for name, case in tones.items()
    }
    row["heldout"] = {name: score for name, score in scores.items() if score}
    voltage = tones["clean"].voltages[0]
    row["memory"] = attempt("memory", lambda: _memory(row, model, voltage))


def read_fitted_arrays(folder: Path, row: Row) -> dict[str, NDArray[Any]]:
    """Check the archive against its file and typed-array identities without pickle."""
    filename = row["archive"]["file"]
    allowed = {f"{n}.npz" for n in EstimatorRegistry.list_names()}
    if filename not in allowed or filename != f"{row['name']}.npz":
        raise ValueError("Unexpected fitted archive filename")
    path = folder / filename
    if hashlib.sha256(path.read_bytes()).hexdigest() != row["archive"]["sha256"]:
        raise ValueError("Fitted archive checksum differs")
    with np.load(path, allow_pickle=False) as archive:
        arrays = {k: archive[k] for k in archive.files}
    if array_identity(arrays) != row["weight_identity"]:
        raise ValueError("Fitted array identity differs")
    return arrays


def inspect_models(output: Path, weights: Path | None = None, seed: int = SEED) -> Row:
    """Run the streaming catalog on fixed diagnostics, with no offline fallback."""
    if type(seed) is not int or seed < 0:
        raise ValueError("Expected a nonnegative integer seed")
    cards = inventory()
    for card in cards:
        if card["kind"] == "random_features":
            validate_learned_evidence(card["name"], evaluation_seed=seed)
    output.mkdir(parents=True, exist_ok=False)
    rows = [_inspect(card, weights, seed, output) for card in cards]
    tones = heldout_tones()
    for row in rows:
        _assess(row, weights, tones)
    return dict(
        schema="ofb-model-audit-v2",
        openfreqbench=__version__,
        python=platform.python_version(),
        numpy=np.__version__,
        platform=platform.machine(),
        fs_hz=FS,
        seed=seed,
        tones_hz=list(TONES),
        track="streaming",
        stimulus="cos(2*pi*hz*arange(n)/fs + PCG64(seed).uniform(-pi,pi)), fresh RNG per tone",
        hashes="SHA256 of C-order little-endian float64 input, or n x 2 [frequency, valid]",
        costs="Construction or checkpoint verification. Timed stream includes Python collection.",
        accuracy_evidence=False,
        models=rows,
    )
