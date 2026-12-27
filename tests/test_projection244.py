"""Check equivalent workloads and reject corrupt projection results."""

import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest
from scripts.projection244 import batch, summarize, verify


def test_projection_chains_the_actual_first_output():
    a, expected = batch(16)
    assert a.shape == (16, 333) and expected.shape == (16, 336)
    for i in (0, 15):
        h = np.lib.stride_tricks.sliding_window_view(a[i, :167], 85)
        first = h.T @ a[i, 167:].reshape(83, 2)
        np.testing.assert_allclose(expected[i, :170], first.ravel(), atol=1e-12)
        np.testing.assert_allclose(expected[i, 170:], (h @ first).ravel(), atol=1e-12)


def test_projection_checks_reject_nonfinite_or_incomplete_results():
    with pytest.raises(ValueError, match="Nonfinite"):
        verify(np.array([np.nan]), np.array([np.nan]), True)
    with pytest.raises(ValueError, match="timing"):
        summarize([dict(batch=1, backend="probe", workers=1, trial=0, ms=1, max_abs=0)])


def test_projection_harness_reports_ordered_f64_parity(tmp_path):
    compiler = os.environ.get("PROJECTION244_COMPILER")
    if not compiler:
        pytest.skip("set PROJECTION244_COMPILER to a Zig compiler")
    out = tmp_path / "projection"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.projection244",
            "--skip-wasm",
            "--compiler",
            compiler,
            "--power",
            "CI",
            "--output",
            str(out),
        ],
        cwd=Path(__file__).resolve().parents[1],
        check=True,
    )
    data = json.loads((out / "projection.json").read_bytes())
    assert {x["batch"] for x in data["summary"]} == {1, 16, 128}
    assert all(x["max_abs"] == 0 for x in data["summary"])
