"""Inspect built-in models without turning diagnostic predictions into scores."""

from __future__ import annotations

import hashlib
from pathlib import Path
import platform
from time import perf_counter_ns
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
from openfreqbench.estimators.registry import EstimatorRegistry

FS = 10_000
TONES = (57, 60, 63)
SEED = 231420
Row = dict[str, Any]


def stimulus(hz: int, count: int, seed: int = SEED) -> NDArray[np.float64]:
    """An evaluation-only phase draw shared across all three frequencies."""
    phase = np.random.Generator(np.random.PCG64(seed)).uniform(-np.pi, np.pi)
    return np.cos(2 * np.pi * hz * np.arange(count, dtype=np.float64) / FS + phase)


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
    except (
        ImportError,
        ValueError,
        RuntimeError,
        OSError,
        ArithmeticError,
        np.linalg.LinAlgError,
    ) as exc:
        row["reason"] = str(exc)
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
    return dict(
        schema="ofb-model-audit-v1",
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
