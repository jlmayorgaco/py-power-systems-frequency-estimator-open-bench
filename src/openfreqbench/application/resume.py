"""Identity-checked, per-method checkpoints for restartable experiments."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import tempfile
from typing import Any

import numpy as np
from numpy.typing import NDArray

from openfreqbench.application.identity import digest
from openfreqbench.io.trace_store import DirectoryTraceStore, file_hash


@dataclass(frozen=True)
class ResumeIdentity:
    """All scientific inputs that must match before a method result is reused."""

    recipe_sha256: str
    protocol_sha256: str
    method_id: str
    method_sha256: str
    seed: int
    input_sha256: str
    samples: int

    def key(self) -> str:
        return digest(self.to_dict())

    def to_dict(self) -> dict[str, Any]:
        return {
            "recipe_sha256": self.recipe_sha256,
            "protocol_sha256": self.protocol_sha256,
            "method_id": self.method_id,
            "method_sha256": self.method_sha256,
            "seed": self.seed,
            "input_sha256": self.input_sha256,
            "samples": self.samples,
        }


@dataclass(frozen=True)
class ResumeDecision:
    identity: ResumeIdentity
    reusable: bool
    reason: str
    frequency_hz: NDArray[np.float64] | None = None
    valid: NDArray[np.bool_] | None = None


def make_identity(
    recipe: object,
    protocol: object,
    method_id: str,
    method: object,
    seed: int,
    input_sha256: str,
    samples: int,
) -> ResumeIdentity:
    """Build an identity without depending on recipe file paths or timestamps."""
    if not method_id.strip() or type(seed) is not int or seed < 0 or samples <= 0:
        raise ValueError("Expected a named method and nonnegative integer seed")
    return ResumeIdentity(
        digest(recipe),
        digest(protocol),
        method_id,
        digest(method),
        seed,
        input_sha256,
        samples,
    )


class ResumeLedger:
    """Atomic per-method checkpoints; JSON sidecars mark completed NPZ files."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _paths(self, identity: ResumeIdentity) -> tuple[Path, Path]:
        key = identity.key()
        return self.root / f"{key}.npz", self.root / f"{key}.json"

    def inspect(self, identity: ResumeIdentity) -> ResumeDecision:
        data_path, marker_path = self._paths(identity)
        if not marker_path.exists():
            return ResumeDecision(identity, False, "missing_commit_marker")
        try:
            marker = json.loads(marker_path.read_text(encoding="utf-8"))
            if marker.get("identity") != identity.to_dict():
                return ResumeDecision(identity, False, "identity_mismatch")
            if not data_path.is_file() or file_hash(data_path) != marker.get(
                "data_sha256",
            ):
                return ResumeDecision(identity, False, "data_checksum_mismatch")
            with np.load(data_path, allow_pickle=False) as arrays:
                frequency = np.array(
                    arrays["frequency_hz"],
                    dtype=np.float64,
                    copy=True,
                )
                valid = np.array(arrays["valid"], dtype=np.bool_, copy=True)
            if (
                frequency.ndim != 1
                or frequency.size != identity.samples
                or valid.shape != frequency.shape
                or not np.isfinite(frequency[valid]).all()
            ):
                return ResumeDecision(identity, False, "invalid_or_truncated_arrays")
            frequency.setflags(write=False)
            valid.setflags(write=False)
            return ResumeDecision(identity, True, "verified", frequency, valid)
        except (OSError, KeyError, ValueError, TypeError, json.JSONDecodeError):
            return ResumeDecision(identity, False, "corrupt_checkpoint")

    def commit(
        self,
        identity: ResumeIdentity,
        frequency_hz: NDArray[np.float64],
        valid: NDArray[np.bool_],
    ) -> None:
        frequency = np.asarray(frequency_hz, dtype=np.float64)
        mask = np.asarray(valid)
        if (
            frequency.ndim != 1
            or not frequency.size
            or mask.shape != frequency.shape
            or mask.dtype.kind != "b"
            or not np.isfinite(frequency[mask]).all()
        ):
            raise ValueError("Expected matching frequency and boolean validity vectors")
        current = self.inspect(identity)
        if current.reusable:
            if not (
                current.frequency_hz is not None
                and current.valid is not None
                and np.array_equal(current.frequency_hz, frequency, equal_nan=True)
                and np.array_equal(current.valid, mask)
            ):
                raise ValueError(
                    "Refusing to replace a verified result with different output",
                )
            return
        data_path, marker_path = self._paths(identity)
        temp_data = self._temporary(data_path)
        temp_marker = self._temporary(marker_path)
        try:
            with temp_data.open("wb") as stream:
                np.savez_compressed(stream, frequency_hz=frequency, valid=mask)
                stream.flush()
                os.fsync(stream.fileno())
            marker = {
                "identity": identity.to_dict(),
                "data_sha256": file_hash(temp_data),
            }
            with temp_marker.open("w", encoding="utf-8", newline="\n") as stream:
                json.dump(
                    marker,
                    stream,
                    sort_keys=True,
                    separators=(",", ":"),
                    allow_nan=False,
                )
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_data, data_path)
            os.replace(temp_marker, marker_path)
        finally:
            temp_data.unlink(missing_ok=True)
            temp_marker.unlink(missing_ok=True)

    def schedule(self, identities: list[ResumeIdentity]) -> tuple[ResumeDecision, ...]:
        """Return one decision per requested method/seed; callers run only false entries."""
        return tuple(self.inspect(identity) for identity in identities)

    def import_trace_store(
        self,
        store: DirectoryTraceStore,
    ) -> tuple[ResumeDecision, ...]:
        """Import only fully verified predictions from the production TraceStore."""
        info = store.metadata()
        store.verify()
        plan = info["plan"]
        recipe_key = digest(plan)
        protocol_key = digest(plan["protocol"])
        decisions = []
        for trial in store.read():
            case_record = next(
                item for item in info["cases"] if item["seed"] == trial.case.seed
            )
            for prediction, method_record in zip(
                trial.predictions,
                case_record["predictions"],
                strict=True,
            ):
                method = next(
                    item
                    for item in plan["methods"]
                    if item["id"] == prediction.method_id
                )
                identity = ResumeIdentity(
                    recipe_key,
                    protocol_key,
                    prediction.method_id,
                    digest(
                        {
                            "method": method,
                            "backend": prediction.backend,
                            "code": info["provenance"]["code_sha256"],
                        },
                    ),
                    trial.case.seed,
                    trial.signal_sha256,
                    int(trial.case.t_s.size),
                )
                # TraceStore.read() has already matched this record to the
                # scientific prediction identity and checked the file hashes.
                if method_record["id"] != prediction.method_id:
                    raise ValueError("Trace prediction and method identity mismatch")
                self.commit(identity, prediction.frequency_hz, prediction.valid)
                decisions.append(self.inspect(identity))
        return tuple(decisions)

    @staticmethod
    def _temporary(target: Path) -> Path:
        descriptor, name = tempfile.mkstemp(
            prefix=f".{target.name}.",
            suffix=".tmp",
            dir=target.parent,
        )
        os.close(descriptor)
        return Path(name)
