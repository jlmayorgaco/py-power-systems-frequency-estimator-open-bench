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


def _runtime_package(tmp_path: Path) -> Path:
    package = tmp_path / "runtime-package"
    package.mkdir()
    panel = ROOT / "web" / "panel"
    sources = {
        "runtime.py": panel / "runtime.py",
        "panel_signals.py": ROOT
        / "src"
        / "openfreqbench"
        / "application"
        / "panel_signals.py",
        "panel_metrics.py": ROOT / "src" / "openfreqbench" / "metrics" / "panel.py",
    }
    for name, source in sources.items():
        (package / name).write_bytes(source.read_bytes())
    (package / "specs.json").write_text(
        json.dumps([{"estimator_class": "unused", "defaults": {}} for _ in range(16)]),
        encoding="utf-8",
    )
    return package


def test_candidate_comparison_uses_17_way_shared_grid_and_preserves_marginals(
    tmp_path: Path,
) -> None:
    package = _runtime_package(tmp_path)
    code = """import json, numpy as np, runtime
ref = np.full(8001, 60.0)
y = np.tile(ref, (16, 1))
y[0, :100] = np.nan
candidate = np.full(8001, 60.005)
candidate[:10] = np.nan
candidate[4000:4250] = np.nan
metrics, rows = runtime._candidate_scores(y, ref, candidate)
assert rows.shape == (17, 8001)
assert metrics['post_shared'][0] == .95
assert np.isfinite(metrics['post']).all()
assert metrics['post_coverage'][0] == 1.0
assert metrics['post_coverage'][16] == .95
assert metrics['acquisition_ms'][0] == 10.0
assert metrics['acquisition_ms'][16] == 1.0
assert metrics['onset_shared'][16] == 1.0
assert np.isclose(metrics['post'][16], 5.0)
candidate[4250] = np.nan
below, _ = runtime._candidate_scores(y, ref, candidate)
assert below['post_shared'][0] < .95
assert all(x is None for x in [
    None if np.isnan(v) else float(v) for v in below['post']
])
print(json.dumps({'post_shared': metrics['post_shared'][0], 'post': metrics['post'][16]}))
"""
    result = _run_python(code, pythonpath=str(package))
    payload = json.loads(result.stdout)
    assert payload["post_shared"] == 0.95
    assert payload["post"] == pytest.approx(5.0)


def test_candidate_input_validation_and_observations(tmp_path: Path) -> None:
    package = _runtime_package(tmp_path)
    code = """import numpy as np, runtime
for value in (np.ma.masked_all(8001), [1.0] * 8000, [[1.0] * 8001], [complex(1, 0)] * 8001,
              [float('inf')] + [1.0] * 8000, [1e6 + 1] + [1.0] * 8000):
    try:
        runtime._validate_candidate(value, 8001)
    except ValueError:
        pass
    else:
        raise AssertionError('invalid candidate accepted')
accepted = runtime._validate_candidate([None, float('nan')] + [60.0] * 7999, 8001)
assert np.isnan(accepted[:2]).all() and np.all(accepted[2:] == 60.0)
v = runtime.observations('F01', 0)
assert v.shape == (8001,) and np.isfinite(v).all()
"""
    _run_python(code, pythonpath=str(package))


def test_all_missing_candidate_is_reported_as_method_failure(tmp_path: Path) -> None:
    package = _runtime_package(tmp_path)
    code = """import json, numpy as np, runtime
class Estimator:
    def __init__(self, **kwargs): pass
    def estimate(self, t, v): return np.full(t.shape, 60.0)
runtime._load = lambda: [(Estimator, {}) for _ in runtime.MODULES]
r = json.loads(runtime.run('F01', 0, include_plot=False, candidate=[None] * 8001))
assert r['methods'][-1] == 'Wasm-v1' and r['failures'] == ['Wasm-v1']
assert all(value is None for value in r['scores']['post'][-1:])
assert len(r['scores']['post']) == 17 and r['plot'] is None
"""
    _run_python(code, pythonpath=str(package))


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
