"""Portable, aggregate-only evidence for exploratory registry runs."""

from __future__ import annotations

from collections import Counter
import csv
from itertools import product
import json
import math
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from openfreqbench.application.identity import digest
from openfreqbench.application.matrix import PLAYBACK, Row, plan_matrix
from openfreqbench.application.matrix_freshness import FRESHNESS_COLUMNS
from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.io.trace_store import file_hash, new_directory, write_json
from openfreqbench.metrics.freshness import STATES

_FILES = ("plan.json", "rows.json", "rows.csv")
Sha256 = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Count = Annotated[int, Field(ge=0)]
ErrorName = Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z_0-9]*$")]
Rmse = Annotated[float, Field(ge=0)]


class _Cell(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        allow_inf_nan=False,
        hide_input_in_errors=True,
    )
    scenario: str
    seed: int
    method: str


class _CaseError(_Cell):
    status: Literal["case_error"]
    reason: ErrorName
    rmse_hz: None
    common_rmse_hz: None


class _Signal(_Cell):
    samples: Annotated[int, Field(gt=0)]
    sample_rate_hz: float
    nominal_hz: float
    input_sha256: Sha256
    reference_sha256: Sha256 | None
    reference_kind: Literal["analytic", "unavailable"]
    input_kind: Literal["synthetic", "simulated", "unknown"]
    observation: Literal["phase_a", "single_phase"]
    voltage_unit: Literal["pu", "source"]
    decimation: Annotated[int, Field(gt=0)]
    filter_delay_samples: Count


class _Scores(_Signal):
    scored_samples: Count
    rmse_hz: Rmse | None
    common_samples: Count
    common_first_sample: Count | None
    common_last_sample: Count | None
    common_mask_sha256: Sha256 | None
    common_rmse_hz: Rmse | None


class _MethodError(_Scores):
    status: Literal["method_error"]
    reason: ErrorName


class _Result(_Scores):
    status: Literal["scored", "observed", "invalid", "unavailable"]
    reason: (
        Literal[
            "no valid estimates",
            "unimplemented",
            "missing PI-GRU weights",
            "missing optional PI-GRU runtime",
        ]
        | None
    )
    valid: Count
    valid_fraction: float
    first_valid_sample: Count | None
    latency_samples: Count | None
    config_sha256: Sha256
    weights_sha256: Sha256 | None
    prediction_sha256: Sha256
    valid_mask_sha256: Sha256


class _FreshResult(_Result):
    """A result of a plan that asks for the ``output-freshness-v1`` columns."""

    freshness_declaration: Literal["native", "adapter", "none"] | None
    freshness_rejection: ErrorName | None
    freshness_updated: Count | None
    freshness_retained: Count | None
    freshness_substitute: Count | None
    freshness_invalid: Count | None
    freshness_unknown: Count | None
    freshness_first_updated_sample: Count | None
    freshness_longest_hold_s: Rmse | None
    freshness_age_samples: Count | None
    freshness_age_median_s: Rmse | None
    freshness_age_p95_s: Rmse | None
    freshness_age_max_s: Rmse | None
    freshness_state_sha256: Sha256 | None
    freshness_physical_sha256: Sha256 | None


_SHARED = _Signal.model_fields.keys() - _Cell.model_fields.keys()
_LEADING = ("scenario", "seed", "method", "status", "reason")
_COLUMNS = (*_LEADING, *(key for key in _Result.model_fields if key not in _LEADING))


def _columns(plan: Row) -> tuple[str, ...]:
    return (*_COLUMNS, *FRESHNESS_COLUMNS) if "freshness" in plan else _COLUMNS


def _check_freshness(row: _FreshResult) -> None:
    """Check that the counts, ages and declaration of one cell can coexist."""
    kind = row.freshness_declaration
    if (kind is None) != (row.status == "unavailable"):
        raise ValueError("Freshness needs outputs")
    if kind is None or row.freshness_rejection is not None:
        kept = {"freshness_declaration", "freshness_rejection"} if kind else set()
        if any(getattr(row, k) is not None for k in FRESHNESS_COLUMNS if k not in kept):
            raise ValueError("Unexpected freshness values")
        return
    counts = [getattr(row, f"freshness_{state}") for state in STATES]
    if None in counts or sum(counts) != row.samples:
        raise ValueError("Freshness states must cover every sample")
    updated, retained, substitute, _, unknown = counts
    first, hold = row.freshness_first_updated_sample, row.freshness_longest_hold_s
    support = row.freshness_age_samples
    ages = (
        row.freshness_age_median_s,
        row.freshness_age_p95_s,
        row.freshness_age_max_s,
    )
    if (
        (unknown != row.valid or updated or retained or substitute)
        if kind == "none"
        else unknown
    ):
        raise ValueError("Freshness states contradict the declaration")
    if (
        (first is None) != (not updated)
        or (first is not None and first + updated + retained > row.samples)
        or (hold is None) != (not retained)
        or (retained and not updated)
        or support is None
        or not updated + retained <= support <= updated + retained + substitute
        or any((age is None) != (not support) for age in ages)
        or row.freshness_state_sha256 is None
        or row.freshness_physical_sha256 is None
    ):
        raise ValueError("Inconsistent freshness support")
    known = [age for age in ages if age is not None]
    if known != sorted(known):
        raise ValueError("Inconsistent freshness ages")


def _check_result(row: _Result) -> None:
    if (
        row.valid_fraction != row.valid / row.samples
        or (
            row.valid > 0
            and (
                row.first_valid_sample is None
                or row.first_valid_sample + row.valid > row.samples
            )
        )
        or (not row.valid and row.first_valid_sample is not None)
    ):
        raise ValueError("Invalid coverage")

    reason = None
    if EstimatorRegistry.is_scaffold(row.method):
        reason = "unimplemented"
    elif row.method == "PI_GRU":
        if row.weights_sha256 is None:
            reason = "missing PI-GRU weights"
        elif row.latency_samples is None:
            reason = "missing optional PI-GRU runtime"
    elif row.weights_sha256 is not None:
        raise ValueError("Unexpected weights")

    if reason:
        expected = "unavailable"
    elif not row.valid:
        expected, reason = "invalid", "no valid estimates"
    else:
        expected = "scored" if row.reference_sha256 else "observed"
    if (
        row.status != expected
        or row.reason != reason
        or (row.latency_samples is None) != (expected == "unavailable")
        or (expected == "unavailable" and row.valid)
    ):
        raise ValueError("Inconsistent matrix status")


def _check_scores(row: _Scores) -> None:
    expected = row.valid if isinstance(row, _Result) and row.status == "scored" else 0
    if (row.rmse_hz is not None) != bool(expected) or row.scored_samples != expected:
        raise ValueError("Invalid scoring support")
    first, last = row.common_first_sample, row.common_last_sample
    if not row.common_samples:
        if any(
            v is not None
            for v in (first, last, row.common_rmse_hz, row.common_mask_sha256)
        ):
            raise ValueError("Unexpected common score or interval")
    elif (
        not isinstance(row, _Result)
        or row.common_samples > expected
        or first is None
        or last is None
        or row.first_valid_sample is None
        or first < row.first_valid_sample
        or last >= row.samples
        or last - first + 1 < row.common_samples
        or (first == last) != (row.common_samples == 1)
        or row.common_rmse_hz is None
        or row.common_mask_sha256 is None
    ):
        raise ValueError("Invalid common support")
    elif row.common_samples == row.valid:
        if (
            row.common_mask_sha256 != row.valid_mask_sha256
            or first != row.first_valid_sample
            or row.common_rmse_hz != row.rmse_hz
        ):
            raise ValueError("Equal support requires equal masks and scores")
    elif row.common_mask_sha256 == row.valid_mask_sha256:
        raise ValueError("Different sample counts require different masks")
    elif row.rmse_hz is not None:
        # The common subset cannot contain more squared error than all valid
        # samples. Compare scaled RMSEs instead of squaring large values.
        lower_bound = row.common_rmse_hz * math.sqrt(row.common_samples / expected)
        if lower_bound > row.rmse_hz and not math.isclose(
            lower_bound,
            row.rmse_hz,
            rel_tol=1e-12,
        ):
            raise ValueError("Common squared error exceeds total squared error")


def _check_group(group: list[Row], model: type[_Result] = _Result) -> None:
    """Compare support only among the scored methods of one scenario and seed."""
    first = group[0]
    if first.get("status") == "case_error":
        for row in group:
            if _CaseError.model_validate(row).reason != first["reason"]:
                raise ValueError("Inconsistent case failure")
        return
    scored = []
    for row in group:
        result: _Scores
        if row.get("status") == "method_error":
            result = _MethodError.model_validate(row)
        else:
            result = model.model_validate(row)
            _check_result(result)
            if isinstance(result, _FreshResult):
                _check_freshness(result)
            if result.status == "scored":
                scored.append(result)
        _check_scores(result)
        if any(first[key] != row[key] for key in _SHARED):
            raise ValueError("Methods must share the same input and reference")
    replay = first["scenario"] == PLAYBACK
    if (
        not 0 < first["nominal_hz"] < first["sample_rate_hz"] / 2
        or replay != (first["reference_sha256"] is None)
        or replay != (first["reference_kind"] == "unavailable")
        or replay == (first["input_kind"] == "synthetic")
        or (replay and first["observation"] != "phase_a")
        or (not replay and first["decimation"] != 1)
        or (first["voltage_unit"] == "source") != (first["input_kind"] == "unknown")
        or first["filter_delay_samples"] != (10 if first["decimation"] > 1 else 0)
    ):
        raise ValueError("Inconsistent signal metadata")
    if scored:
        supports = {
            (
                s.common_samples,
                s.common_first_sample,
                s.common_last_sample,
                s.common_mask_sha256,
            )
            for s in scored
        }
        # The excluded warm-up prefixes overlap. Count the longest prefix once,
        # then allow every later gap to remove a different sample.
        masks = {s.valid_mask_sha256: (s.valid, s.first_valid_sample) for s in scored}
        if any(
            masks[s.valid_mask_sha256] != (s.valid, s.first_valid_sample)
            for s in scored
        ):
            raise ValueError("Inconsistent validity masks")
        warmup = max(s.first_valid_sample or 0 for s in scored)
        gaps = sum(first["samples"] - n - (start or 0) for n, start in masks.values())
        minimum = first["samples"] - warmup - gaps
        if len(supports) != 1 or scored[0].common_samples < minimum:
            raise ValueError("Inconsistent common support")


def _audit(plan: Row, rows: list[Row]) -> dict[str, int]:
    if (
        not isinstance(plan, dict)
        or not {"seed", "trials"} <= plan.keys()
        or any(
            not isinstance(plan.get(key), list)
            or not all(isinstance(v, str) for v in plan[key])
            for key in ("methods", "scenarios")
        )
    ):
        raise ValueError("Invalid matrix plan")
    expected = plan_matrix(
        plan["methods"],
        plan["scenarios"],
        plan["seed"],
        plan["trials"],
        freshness="freshness" in plan,
    )
    if digest(expected) != digest(plan):
        raise ValueError("Invalid matrix plan")
    if not isinstance(rows, list) or len(rows) != plan["cells"]:
        raise ValueError("Incomplete matrix")
    width = len(plan["methods"])
    seeds = range(plan["seed"], plan["seed"] + plan["trials"])
    for i, (scenario, seed) in enumerate(product(plan["scenarios"], seeds)):
        group = rows[i * width : (i + 1) * width]
        for row, method in zip(group, plan["methods"], strict=True):
            if not isinstance(row, dict) or (
                row.get("scenario"),
                row.get("seed"),
                row.get("method"),
            ) != (scenario, seed, method):
                raise ValueError("Missing, duplicate or out-of-order matrix cell")
        _check_group(group, _FreshResult if "freshness" in plan else _Result)
    configs: dict[tuple[str, float, float], str] = {}
    weights = set()
    for row in rows:
        if "config_sha256" in row:
            key = (row["method"], row["sample_rate_hz"], row["nominal_hz"])
            if configs.setdefault(key, row["config_sha256"]) != row["config_sha256"]:
                raise ValueError("Method configuration changed across inputs")
            if row["method"] == "PI_GRU":
                weights.add(row["weights_sha256"])
    if len(weights) > 1:
        raise ValueError("PI-GRU weights changed across inputs")
    return dict(sorted(Counter(row["status"] for row in rows).items()))


def _manifest(folder: Path, cells: int, counts: dict[str, int]) -> Row:
    return {
        "schema": "ofb-matrix-v1",
        "cells": cells,
        "counts": counts,
        "files": {name: file_hash(folder / name) for name in _FILES},
    }


def export_matrix(output: Path, plan: Row, rows: list[Row]) -> Row:
    """Validate and atomically publish a new evidence directory."""
    with new_directory(output) as stage:
        counts = _audit(plan, rows)
        write_json(stage / "plan.json", plan)
        with (stage / "rows.json").open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(rows, stream, indent=2, allow_nan=False)
            stream.write("\n")
        with (stage / "rows.csv").open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(
                stream,
                fieldnames=_columns(plan),
                lineterminator="\n",
            )
            writer.writeheader()
            writer.writerows(rows)
        manifest = _manifest(stage, len(rows), counts)
        write_json(stage / "manifest.json", manifest)
        (stage / "manifest.sha256").write_text(
            file_hash(stage / "manifest.json"),
            encoding="ascii",
        )
        return verify_matrix(stage)


def _unique_object(pairs: list[tuple[str, Any]]) -> Row:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return obj


def _check_csv(path: Path, rows: list[Row], columns: tuple[str, ...]) -> None:
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        if next(reader, []) != list(columns):
            raise ValueError("Unexpected CSV header")
        for record, row in zip(reader, rows, strict=True):
            if record != [
                str(row[key]) if row.get(key) is not None else "" for key in columns
            ]:
                raise ValueError("CSV and JSON differ")


def verify_matrix(output: Path) -> Row:
    """Verify file digests and scientific invariants without model or playback files.

    The manifest is unsigned. Compare its hash with a trusted copy to identify
    a particular run. Reproducing numerical results requires a separate run.
    """
    files = set(output.iterdir())
    if (
        output.is_symlink()
        or {p.name for p in files} != {*_FILES, "manifest.json", "manifest.sha256"}
        or any(p.is_symlink() or not p.is_file() for p in files)
    ):
        raise ValueError("Expected only regular matrix evidence files")
    if (output / "manifest.sha256").read_bytes() != file_hash(
        output / "manifest.json",
    ).encode("ascii"):
        raise ValueError("Manifest checksum mismatch")
    manifest, plan, rows = (
        json.loads(
            (output / name).read_text(encoding="utf-8"),
            object_pairs_hook=_unique_object,
        )
        for name in ("manifest.json", "plan.json", "rows.json")
    )
    counts = _audit(plan, rows)
    expected = _manifest(output, len(rows), counts)
    if digest(manifest) != digest(expected):
        raise ValueError("Matrix checksum or count mismatch")
    try:
        _check_csv(output / "rows.csv", rows, _columns(plan))
    except csv.Error as exc:
        raise ValueError("Invalid matrix CSV") from exc
    return expected
