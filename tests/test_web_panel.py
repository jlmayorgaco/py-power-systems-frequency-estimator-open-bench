"""Tests for the isolated, deterministic browser payload."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPO = os.environ.get("OFB_P03_REPO")


def _run_python(code: str, *, pythonpath: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = pythonpath
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=True,
    )


def test_generator_and_scorer_in_subprocess(tmp_path) -> None:
    from scripts.build_studies import panel_zip

    panel = tmp_path / "panel.zip"
    panel_zip(panel)
    code = """import json, numpy as np
from panel_signals import generate, array_hash
from panel_metrics import score
t, v, f, _ = generate('F01', 0)
assert (len(t), len(v), len(f)) == (8001, 8001, 8001)
assert t[0] == 0 and t[-1] == .8
y = np.tile(f, (16, 1))
s = score(y, f)
assert len(s['post']) == len(s['post_shared']) == 16
assert np.allclose(s['post'], 0)
print(json.dumps({'sha': array_hash(v), 'post': s['post'][0]}))
"""
    result = _run_python(code, pythonpath=str(panel))
    payload = json.loads(result.stdout)
    assert len(payload["sha"]) == 64
    assert payload["post"] == 0


@pytest.fixture(scope="module")
def panel_zip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if not REPO or not Path(REPO).is_dir():
        pytest.skip("Set OFB_P03_REPO to a checkout containing the pinned P03 revision")
    target = tmp_path_factory.mktemp("panel") / "panel.zip"
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.pack_panel",
            "--repo",
            str(REPO),
            "--output",
            str(target),
        ],
        cwd=ROOT,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    return target


def test_pack_cli_is_minimal_and_reproducible(panel_zip: Path, tmp_path: Path) -> None:
    names = set(ZipFile(panel_zip).namelist())
    assert {
        "runtime.py",
        "panel_signals.py",
        "panel_metrics.py",
        "specs.json",
        "LICENSE",
    } <= names
    assert "estimators/__init__.py" in names
    assert {
        f"estimators/{m}.py"
        for m in (
            "ekf",
            "esprit",
            "ipdft",
            "koopman",
            "lkf2",
            "pll",
            "prony",
            "ra_ekf",
            "rls",
            "sogi_fll",
            "sogi_pll",
            "tft",
            "tkeo",
            "type3_sogi_pll",
            "ukf",
            "zcd",
        )
    } <= names
    assert all(
        "torch" not in name.lower() and "paper" not in name.lower() for name in names
    )
    from scripts.build_studies import panel_zip as offline_pack

    packaged = tmp_path / "packaged.zip"
    offline_pack(packaged)
    with ZipFile(packaged) as actual, ZipFile(panel_zip) as expected:
        assert set(actual.namelist()) == names
        for name in names:
            assert actual.read(name) == expected.read(name)
    copy = tmp_path / "again.zip"
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.pack_panel",
            "--repo",
            str(REPO),
            "--output",
            str(copy),
        ],
        cwd=ROOT,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    assert panel_zip.read_bytes() == copy.read_bytes()


@pytest.mark.skipif(
    os.environ.get("OFB_PANEL_RUN") != "1",
    reason="opt-in: executes 16 estimators",
)
def test_actual_panel_run(panel_zip: Path) -> None:
    code = """import json, runtime
r = json.loads(runtime.run('F01', 0, include_plot=False))
assert r['case'] == 'F01' and r['block'] == 0
assert len(r['methods']) == 16 and not r['failures']
assert r['plot'] is None and len(r['scores']['post']) == 16
print(json.dumps({'failures': r['failures'], 'input_sha256': r['input_sha256']}))
"""
    result = _run_python(code, pythonpath=str(panel_zip))
    payload = json.loads(result.stdout)
    assert len(payload["input_sha256"]) == 64
