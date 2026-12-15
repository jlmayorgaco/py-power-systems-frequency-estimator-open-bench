"""Trace persistence, interrupted writes, structural integrity and fresh-process replay."""

from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from openfreqbench.application.protocol import rescore
from openfreqbench.io.recipes import load_recipe
from openfreqbench.io.trace_store import DirectoryTraceStore, file_hash
from openfreqbench.runners.paired import run_registered_pairs
from openfreqbench.scenarios.g4.ibr_fault_v1 import IbrFaultV1

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def study(tmp_path):
    plan = load_recipe(ROOT / "examples/paired_ibr.yaml", runs=1)
    params = {**dict(plan.parameters), "duration_s": 0.55}
    plan = replace(plan, parameters=tuple(sorted(params.items())))
    trial = next(
        run_registered_pairs(
            IbrFaultV1(**params),
            [m.id for m in plan.methods],
            master_seed=plan.master_seed,
            n_runs=1,
        ),
    )
    store = DirectoryTraceStore(tmp_path / "study")
    store.save(plan, [trial], {"code_sha256": "test-code"})
    return store, plan, trial


def test_roundtrip_and_external_reader(study, tmp_path):
    store, plan, original = study
    loaded = next(store.read())
    assert store.verify() == 1
    assert original.signal_sha256 == loaded.signal_sha256
    for a, b in zip(original.predictions, loaded.predictions, strict=True):
        np.testing.assert_array_equal(a.frequency_hz, b.frequency_hz)
        np.testing.assert_array_equal(a.valid, b.valid)
        assert a.scores == b.scores
        assert b.scores[-1].rmse_hz is None
    assert (
        rescore(loaded, plan.protocol).predictions[0].scores
        == original.predictions[0].scores
    )
    with np.load(next((store.root / "traces").glob("*.npz")), allow_pickle=False) as d:
        assert set(d) == {
            "seed",
            "t",
            "v",
            "reference",
            "ZeroCrossing",
            "ZeroCrossing_valid",
            "EKF_Freq",
            "EKF_Freq_valid",
        }
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    cmd = """from openfreqbench.io.trace_store import DirectoryTraceStore
from pathlib import Path
t=next(DirectoryTraceStore(Path('study')).read())
assert t.predictions[1].scores[-1].peak_hz is None
print(t.signal_sha256)"""
    assert (
        subprocess.check_output(
            [sys.executable, "-B", "-c", cmd],
            cwd=tmp_path,
            env=env,
            text=True,
        ).strip()
        == original.signal_sha256
    )


def test_conflict_and_interrupted_study(study, tmp_path):
    store, plan, trial = study
    with pytest.raises(FileExistsError):
        store.save(plan, [trial], {"code_sha256": "test-code"})

    def interrupted():
        yield trial
        raise RuntimeError("interrupted")

    destination = tmp_path / "incomplete"
    with pytest.raises(RuntimeError, match="interrupted"):
        DirectoryTraceStore(destination).save(
            plan,
            interrupted(),
            {"code_sha256": "test-code"},
        )
    assert not destination.exists()


@pytest.mark.parametrize("artifact", ["traces", "plan.lock.json", "manifest.json"])
def test_corruption_prevents_loading(study, artifact):
    store, _, _ = study
    path = store.root / artifact
    if path.is_dir():
        path = next(path.iterdir())
    content = bytearray(path.read_bytes())
    content[3] ^= 1
    path.write_bytes(content)
    with pytest.raises(ValueError, match="checksum"):
        store.verify()


@pytest.mark.parametrize("change", ["path", "version", "identity"])
def test_reject_unknown_manifest_even_with_new_checksum(study, change):
    store, _, _ = study
    path = store.root / "manifest.json"
    obj = json.loads(path.read_text())
    if change == "version":
        obj["schema"] = "unknown"
    elif change == "path":
        obj["cases"][0]["file"] = "../other.npz"
    else:
        obj["cases"][0]["predictions"][0]["prediction_id"] = "wrong"
    path.write_text(json.dumps(obj))
    (store.root / "manifest.sha256").write_text(file_hash(path))
    with pytest.raises(ValueError):
        store.verify()
