import json
from pathlib import Path
import shutil
import subprocess

import numpy as np
import pytest
from scripts.parity239 import compare, digest, load_modules


def manifest_at(folder):
    modules = {}
    for name in ("portable", "simd"):
        data = name.encode()
        sha = digest(data)
        file = f"{name}.{sha[:16]}.wasm"
        (folder / file).write_bytes(data)
        modules[name] = dict(file=file, sha256=sha, bytes=len(data))
    path = folder / "manifest.json"
    path.write_text(json.dumps(dict(schema="ofb-wire-v2", modules=modules)))
    return path, modules


def test_manifest_requires_all_modules_and_valid_bytes(tmp_path):
    path, modules = manifest_at(tmp_path)
    assert set(load_modules(path)[1]) == {"portable", "simd"}
    for bad in ({}, {"portable": modules["portable"]}):
        path.write_text(json.dumps(dict(schema="ofb-wire-v2", modules=bad)))
        with pytest.raises(ValueError, match="Complete"):
            load_modules(path)
    path.write_text(json.dumps(dict(schema="ofb-wire-v2", modules=modules)))
    (tmp_path / modules["simd"]["file"]).write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="corrupt"):
        load_modules(path)


def test_empty_runtime_jobs_rejected(tmp_path):
    if not shutil.which("node"):
        pytest.skip("Node required")
    jobs = tmp_path / "jobs.json"
    jobs.write_text("[]")
    script = Path(__file__).resolve().parents[1] / "scripts/parity239.cjs"
    proc = subprocess.run(
        ["node", str(script), str(jobs), "node"],
        capture_output=True,
        text=True,
    )
    assert proc.returncode != 0
    assert "Nonempty parity jobs" in proc.stderr


def test_compare_rejects_nonfinite_reference_clock_and_frequency():
    values = (
        np.arange(3, dtype=float),
        np.arange(3, dtype=float),
        np.ones(3, dtype=np.uint8),
        np.zeros(3, dtype=np.uint8),
    )
    with pytest.raises(ValueError, match="reference values"):
        compare(values, (np.array([0.0, np.nan, 2.0]), *values[1:]), 1)
    with pytest.raises(ValueError, match="reference values"):
        compare(values, (values[0], np.array([0.0, np.inf, 2.0]), *values[2:]), 1)


def test_compare_requires_one_dimensional_arrays_and_exact_semantics():
    values = (
        np.arange(3, dtype=float),
        np.arange(3, dtype=float),
        np.ones(3, dtype=np.uint8),
        np.zeros(3, dtype=np.uint8),
    )
    matrix = (values[0].reshape(1, 3), *values[1:])
    with pytest.raises(ValueError, match="canonical wire dimensions"):
        compare(matrix, matrix, 1)
    bad_mask = (*values[:2], np.array([1, 2, 1], dtype=np.uint8), values[3])
    with pytest.raises(ValueError, match="Invalid reference mask"):
        compare(values, bad_mask, 1)
