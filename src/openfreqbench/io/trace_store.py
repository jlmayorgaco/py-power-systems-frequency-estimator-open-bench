"""A versioned study directory. Never deserialize executable objects or load code from a study."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from zipfile import BadZipFile

import numpy as np

from openfreqbench.application.identity import (
    UNITS,
    digest,
    evaluation_id,
    prediction_id,
)
from openfreqbench.application.paired import EventCase, PairedTrial, Prediction
from openfreqbench.application.protocol import EvaluationProtocol
from openfreqbench.application.spec import ExperimentSpec
from openfreqbench.metrics.event_windows import Window, WindowScore

SCHEMA = "ofb-study-v1"


def file_hash(path: Path) -> str:
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(block)
    return checksum.hexdigest()


def write_json(path: Path, data: dict[str, Any]) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, indent=2, allow_nan=False, ensure_ascii=False)
        stream.write("\n")


@contextmanager
def new_directory(target: Path) -> Iterator[Path]:
    """Publish a complete result by sibling rename, avoiding partial output on failure."""
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"Output already exists: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".ofb-", dir=target.parent) as temp:
        pending = Path(temp) / "pending"
        pending.mkdir()
        yield pending
        if target.exists() or target.is_symlink():
            raise FileExistsError(f"Output already exists: {target}")
        pending.rename(target)


def protocol_from_plan(plan: dict[str, Any]) -> EvaluationProtocol:
    values = dict(plan["protocol"])
    values["windows"] = tuple(Window(**item) for item in values["windows"])
    return EvaluationProtocol(**values)


def trace_arrays(trial: PairedTrial) -> dict[str, Any]:
    arrays: dict[str, Any] = {
        "seed": np.int64(trial.case.seed),
        "t": trial.case.t_s,
        "v": trial.case.v_pu,
    }
    if trial.case.reference_hz is not None:
        arrays["reference"] = trial.case.reference_hz
    for p in trial.predictions:
        arrays[p.method_id] = p.frequency_hz
        arrays[p.method_id + "_valid"] = p.valid
    return arrays


def _identities(
    trial: PairedTrial,
    plan: dict[str, Any],
    code: str,
    protocol: EvaluationProtocol,
) -> list[dict[str, Any]]:
    records = []
    for p, method in zip(trial.predictions, plan["methods"], strict=True):
        if p.method_id != method["id"]:
            raise ValueError("Unexpected method order")
        key = prediction_id(trial.case, method, backend=p.backend, code=code)
        records.append(
            {
                "id": p.method_id,
                "backend": p.backend,
                "prediction_id": key,
                "evaluation_id": evaluation_id(trial.case, p, key, protocol),
                "scores": [asdict(s) for s in p.scores],
            },
        )
    return records


class DirectoryTraceStore:
    """A single signal and reference array per realization, shared by all methods."""

    def __init__(self, root: Path):
        self.root = Path(root)

    def save(
        self,
        plan: ExperimentSpec,
        trials: Iterable[PairedTrial],
        provenance: dict[str, Any],
    ) -> None:
        with new_directory(self.root) as folder:
            locked = plan.to_dict()
            write_json(folder / "plan.lock.json", locked)
            (folder / "traces").mkdir()
            cases = []
            for seed, trial in zip(plan.seeds, trials, strict=True):
                if (
                    trial.case.seed != seed
                    or trial.signal_sha256 != trial.case.signal_sha256()
                ):
                    raise ValueError("Trial seed or signal mismatch")
                name = f"traces/{seed}.npz"
                path = folder / name
                np.savez(path, **trace_arrays(trial))
                cases.append(
                    {
                        "seed": seed,
                        "samples": trial.case.t_s.size,
                        "signal_sha256": trial.signal_sha256,
                        "file": name,
                        "sha256": file_hash(path),
                        "predictions": _identities(
                            trial,
                            locked,
                            provenance["code_sha256"],
                            plan.protocol,
                        ),
                    },
                )
            manifest = {
                "schema": SCHEMA,
                "units": UNITS,
                "plan_sha256": digest(locked),
                "plan_file_sha256": file_hash(folder / "plan.lock.json"),
                "provenance": provenance,
                "cases": cases,
            }
            write_json(folder / "manifest.json", manifest)
            (folder / "manifest.sha256").write_text(
                file_hash(folder / "manifest.json"),
                encoding="ascii",
            )
            # Validate the persisted representation before publishing it.
            DirectoryTraceStore(folder).verify()

    def _file(self, name: str) -> Path:
        path = self.root / name
        if not path.resolve().is_relative_to(self.root.resolve()) or path.is_symlink():
            raise ValueError("Path outside study")
        return path

    def metadata(self) -> dict[str, Any]:
        manifest = self._file("manifest.json")
        if self._file("manifest.sha256").read_text(
            encoding="ascii",
        ).strip() != file_hash(manifest):
            raise ValueError("Manifest checksum mismatch")
        info = json.loads(manifest.read_text(encoding="utf-8"))
        if info["schema"] != SCHEMA or info["units"] != UNITS:
            raise ValueError("Unsupported study schema or units")
        path = self._file("plan.lock.json")
        if file_hash(path) != info["plan_file_sha256"]:
            raise ValueError("Plan checksum mismatch")
        plan = json.loads(path.read_text(encoding="utf-8"))
        seeds = plan["seeds"]
        if plan["schema_version"] != 1 or digest(plan) != info["plan_sha256"]:
            raise ValueError("Invalid plan")
        if (
            not seeds
            or len(seeds) != len(set(seeds))
            or any(type(s) is not int or s < 0 for s in seeds)
        ):
            raise ValueError("Invalid seed schedule")
        if [item["seed"] for item in info["cases"]] != seeds or plan["runs"] != len(
            seeds,
        ):
            raise ValueError("Incomplete study")
        return {**info, "plan": plan}

    def read(self) -> Iterator[PairedTrial]:
        info = self.metadata()
        plan = info["plan"]
        params = plan["scenario"]["parameters"]
        protocol = protocol_from_plan(plan)
        for item in info["cases"]:
            name = f"traces/{item['seed']}.npz"
            if item["file"] != name:
                raise ValueError("Unexpected trace path")
            path = self._file(name)
            if file_hash(path) != item["sha256"]:
                raise ValueError(f"Trace checksum mismatch for {name}")
            try:
                with np.load(path, allow_pickle=False) as arrays:
                    data = dict(arrays)
            except (BadZipFile, EOFError, TypeError, ValueError) as exc:
                raise ValueError(f"Invalid trace for {name}") from exc
            if int(data["seed"]) != item["seed"] or data["t"].size != item["samples"]:
                raise ValueError("Trace seed or length mismatch")
            case = EventCase(
                plan["scenario"]["id"],
                item["seed"],
                params["fs_hz"],
                params["nominal_hz"],
                params["event_s"],
                data["t"],
                data["v"],
                data.get("reference"),
            )
            if case.signal_sha256() != item["signal_sha256"]:
                raise ValueError("Trace input mismatch")
            predictions = []
            for record in item["predictions"]:
                method = record["id"]
                y, mask = data[method], data[method + "_valid"]
                if (
                    y.shape != case.t_s.shape
                    or y.dtype.kind != "f"
                    or y.dtype.itemsize != 8
                ):
                    raise ValueError("Invalid stored prediction")
                if (
                    mask.shape != y.shape
                    or mask.dtype.kind != "b"
                    or np.any(mask & ~np.isfinite(y))
                ):
                    raise ValueError("Invalid stored mask")
                y.setflags(write=False)
                mask.setflags(write=False)
                scores = tuple(WindowScore(**s) for s in record["scores"])
                predictions.append(
                    Prediction(method, y, mask, scores, record["backend"]),
                )
            trial = PairedTrial(case, item["signal_sha256"], tuple(predictions))
            if (
                _identities(trial, plan, info["provenance"]["code_sha256"], protocol)
                != item["predictions"]
            ):
                raise ValueError("Scientific identity mismatch")
            yield trial

    def verify(self) -> int:
        return sum(1 for _ in self.read())
