"""Matrix evidence remains checkable without saved observations or model files."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from openfreqbench.application.matrix import Row, evaluate_matrix, plan_matrix
from openfreqbench.estimators.common.types import EstimatorOutput
from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.io.matrix import export_matrix, verify_matrix
from openfreqbench.io.trace_store import file_hash


@pytest.fixture(scope="module")
def run() -> tuple[Row, list[Row]]:
    plan = plan_matrix(
        ["Baseline_Passthrough", "ZeroCrossing"],
        ["G1_E2_Gaussian_Noise"],
        40124,
        2,
    )
    return plan, evaluate_matrix(plan)


@pytest.fixture
def evidence(tmp_path: Path, run: tuple[Row, list[Row]]) -> Path:
    folder = tmp_path / "evidence"
    manifest = export_matrix(folder, *run)
    assert manifest == verify_matrix(folder)
    assert manifest["counts"] == {"scored": 4}
    assert manifest["files"] == {
        name: file_hash(folder / name)
        for name in ("plan.json", "rows.json", "rows.csv")
    }
    return folder


def _rehash(folder: Path, **changes: object) -> None:
    """Recalculate checksums so that semantic controls are tested independently."""
    path = folder / "manifest.json"
    manifest = json.loads(path.read_bytes())
    for name in manifest["files"]:
        manifest["files"][name] = file_hash(folder / name)
    path.write_text(json.dumps({**manifest, **changes}), encoding="utf-8")
    (folder / "manifest.sha256").write_text(file_hash(path), encoding="ascii")


@pytest.mark.parametrize(
    "name",
    ["plan.json", "rows.json", "rows.csv", "manifest.json", "manifest.sha256"],
)
def test_reject_any_file_change(evidence: Path, name: str) -> None:
    path = evidence / name
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="checksum"):
        verify_matrix(evidence)


@pytest.mark.parametrize(
    "change",
    [
        {"schema": "ofb-matrix-v2"},
        {"counts": {"scored": 3, "observed": 1}},
        {"cells": 4.0},
        {"private": "unknown"},
    ],
)
def test_manifest_schema_and_counts(evidence: Path, change: Row) -> None:
    _rehash(evidence, **change)
    with pytest.raises(ValueError, match="checksum or count"):
        verify_matrix(evidence)


@pytest.mark.parametrize(
    "change",
    [
        {"method": "ZeroCrossing"},
        {"status": "observed"},
        {"valid": True},
        {"valid_fraction": 0.25},
        {"first_valid_sample": 1},
        {"input_sha256": "a" * 64},
        {"input_kind": "unknown"},
        {"reference_sha256": "a" * 64},
        {"prediction_sha256": "invalid"},
        {"config_sha256": "a" * 64},
        {"weights_sha256": "a" * 64},
        {"scored_samples": 1},
        {"rmse_hz": float("inf")},
        {"common_mask_sha256": "a" * 64},
        {"common_samples": 0},
        {"common_last_sample": 20_000},
        {"common_first_sample": 0},
        {"common_rmse_hz": -1},
        {"path": "/private"},
    ],
)
def test_reject_inconsistent_cells_even_after_rehash(
    evidence: Path,
    change: Row,
) -> None:
    path = evidence / "rows.json"
    rows = json.loads(path.read_bytes())
    rows[0].update(change)
    path.write_text(json.dumps(rows), encoding="utf-8")
    _rehash(evidence)
    with pytest.raises(ValueError) as exc:
        verify_matrix(evidence)
    assert "CSV" not in str(exc.value)


def test_csv_is_checked_against_json(evidence: Path) -> None:
    path = evidence / "rows.csv"
    path.write_bytes(path.read_bytes().replace(b"scored,", b"invalid,", 1))
    _rehash(evidence)
    with pytest.raises(ValueError, match="CSV and JSON"):
        verify_matrix(evidence)
    path.write_bytes(b'"unterminated')
    _rehash(evidence)
    with pytest.raises(ValueError, match="Invalid matrix CSV"):
        verify_matrix(evidence)


def test_unknown_id_or_duplicate_key_in_plan(evidence: Path) -> None:
    path = evidence / "plan.json"
    original = path.read_bytes()
    for broken in (
        original.replace(b"ZeroCrossing", b"Unknown"),
        b'{"trials": 1,' + original[1:],
    ):
        path.write_bytes(broken)
        _rehash(evidence)
        with pytest.raises(
            ValueError,
            match=r"Unknown registry IDs|Duplicate JSON key",
        ):
            verify_matrix(evidence)


def test_unexpected_or_missing_file(evidence: Path) -> None:
    (evidence / "other").touch()
    with pytest.raises(ValueError, match="regular matrix evidence"):
        verify_matrix(evidence)
    (evidence / "other").unlink()
    (evidence / "rows.json").unlink()
    with pytest.raises(ValueError, match="regular matrix evidence"):
        verify_matrix(evidence)


def test_atomic_export_and_overwrite_protection(
    tmp_path: Path,
    run: tuple[Row, list[Row]],
) -> None:
    plan, rows = run
    folder = tmp_path / "results"
    with pytest.raises(ValueError, match="Incomplete"):
        export_matrix(folder, plan, rows[:-1])
    assert not folder.exists()
    export_matrix(folder, plan, rows)
    with pytest.raises(FileExistsError):
        export_matrix(folder, plan, rows)
    assert verify_matrix(folder)["cells"] == 4


@pytest.mark.parametrize("disjoint", [False, True])
def test_gapped_or_disjoint_masks_do_not_imply_continuous_support(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    disjoint: bool,
) -> None:
    def even(self: object, voltage: float, timestamp: float) -> EstimatorOutput:
        return EstimatorOutput(
            frequency_hz=60.0,
            valid=round(timestamp * 10000) % 2 == 0,
        )

    def sparse(self: object, voltage: float, timestamp: float) -> EstimatorOutput:
        index = round(timestamp * 10000)
        return EstimatorOutput(
            frequency_hz=60.0,
            valid=index % 2 == 1 if disjoint else index % 3 == 0,
        )

    monkeypatch.setattr(EstimatorRegistry.get("Baseline_Passthrough"), "update", even)
    monkeypatch.setattr(EstimatorRegistry.get("ZeroCrossing"), "update", sparse)
    plan = plan_matrix(
        ["Baseline_Passthrough", "ZeroCrossing"],
        ["G1_E2_Gaussian_Noise"],
        40124,
        1,
    )
    rows = evaluate_matrix(plan)
    output = tmp_path / "sparse"
    assert export_matrix(output, plan, rows)["counts"] == {"scored": 2}
    for row in json.loads((output / "rows.json").read_bytes()):
        assert row["scored_samples"] > 0
        if disjoint:
            assert row["common_samples"] == 0
            assert row["common_rmse_hz"] is None and row["common_mask_sha256"] is None
            assert (
                row["common_first_sample"] is None and row["common_last_sample"] is None
            )
        else:
            indices = range(0, row["samples"], 6)
            assert row["common_samples"] == len(indices)
            assert (row["common_first_sample"], row["common_last_sample"]) == (
                indices[0],
                indices[-1],
            )
