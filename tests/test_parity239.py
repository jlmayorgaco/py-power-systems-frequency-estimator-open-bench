import json
from pathlib import Path
import shutil
import subprocess

import pytest
from scripts.parity239 import digest, load_modules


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
