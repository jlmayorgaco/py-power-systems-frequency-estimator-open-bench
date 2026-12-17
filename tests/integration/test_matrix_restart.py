"""Interrupt a local matrix, including an uncommitted partial record, then resume."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from openfreqbench.application import matrix
from openfreqbench.cli.app import app
from openfreqbench.io.matrix import export_matrix, verify_matrix
from openfreqbench.io.matrix_checkpoint import MatrixCheckpoint


def test_crash_resume_replay(tmp_path, monkeypatch):
    plan = matrix.plan_matrix(["ZeroCrossing", "TFT"], ["G1_E2_Gaussian_Noise"], 433, 4)
    expected = matrix.evaluate_matrix(plan)
    root = tmp_path / "restart"
    real = matrix._case
    calls = []

    def interrupt(task):
        calls.append(task.seed)
        if task.seed == 435:
            raise InterruptedError
        return real(task)

    monkeypatch.setattr(matrix, "_case", interrupt)
    with pytest.raises(InterruptedError):
        matrix.evaluate_matrix(plan, checkpoint=root)
    assert calls == [433, 434, 435]
    assert len(list(root.glob("*/group.json"))) == 2
    (root / ".ofb-interrupted").mkdir()
    (root / ".ofb-interrupted" / "group.json").write_text("{")
    monkeypatch.setattr(matrix, "_case", real)
    resumed = matrix.evaluate_matrix(plan, workers=2, checkpoint=root)
    assert resumed == expected

    def unexpected(task):
        raise AssertionError(task.seed)

    monkeypatch.setattr(matrix, "_case", unexpected)
    assert matrix.evaluate_matrix(plan, checkpoint=root) == expected
    manifest = export_matrix(tmp_path / "verified", plan, resumed)
    assert verify_matrix(tmp_path / "verified") == manifest
    with pytest.raises(ValueError, match="Incompatible"):
        matrix.evaluate_matrix(dict(plan, seed=99), checkpoint=root)
    path = next(root.glob("[0-9a-f]*/group.json"))
    broken = json.loads(path.read_text())
    broken["rows"][0]["valid"] = 0
    path.write_text(json.dumps(broken))
    with pytest.raises(ValueError, match="Corrupt"):
        matrix.evaluate_matrix(plan, checkpoint=root)


def test_restart_unavailable_and_external_identity(tmp_path: Path):
    plan = matrix.plan_matrix(["PI_GRU", "ZeroCrossing"], [matrix.PLAYBACK], 4, 1)
    weights = tmp_path / "absent"
    source = tmp_path / "replay"
    cache = tmp_path / "cache"
    before = matrix.evaluate_matrix(
        plan,
        playback=source,
        weights=weights,
        checkpoint=cache,
    )
    assert all(row["status"] == "case_error" for row in before)
    assert before == matrix.evaluate_matrix(
        plan,
        playback=source,
        weights=weights,
        checkpoint=cache,
    )
    source.write_text("changed")
    with pytest.raises(ValueError, match="Incompatible"):
        matrix.evaluate_matrix(plan, playback=source, weights=weights, checkpoint=cache)
    store = MatrixCheckpoint(tmp_path / "second", plan, source, weights)
    weights.write_bytes(b"weight digest only")
    with pytest.raises(ValueError, match="changed"):
        store.verify_sources()


def test_crash_during_group_publication(tmp_path, monkeypatch):
    root = tmp_path / "cache"
    store = MatrixCheckpoint(root, {"trials": 1}, None, None)

    def interrupt(path, data):
        path.write_text("{")
        raise OSError("interrupted write")

    with monkeypatch.context() as patch:
        patch.setattr("openfreqbench.io.matrix_checkpoint.write_json", interrupt)
        with pytest.raises(OSError):
            store.save("x", 1, [])
    assert store.read("x", 1) is None
    store.save("x", 1, [{"status": "invalid"}])
    assert store.read("x", 1) == [{"status": "invalid"}]


def test_reject_nested_checkpoint(tmp_path):
    args = [
        "matrix",
        "run",
        "-o",
        str(tmp_path / "out"),
        "--checkpoint-dir",
        str(tmp_path / "out" / "cache"),
    ]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 1
    assert not (tmp_path / "out").exists()
