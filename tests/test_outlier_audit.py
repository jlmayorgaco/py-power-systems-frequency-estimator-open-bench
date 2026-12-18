"""Independent checks for the #230 study, including a batch least-squares oracle."""

import csv
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest
from scripts.outlier_audit import METHODS, RECORDS, WINDOWS, metrics, record, run
from scripts.outlier_rls import _registry_probe, pole, replay
from scripts.outlier_tkeo import _difference

from openfreqbench.application.control_audit import (
    CASES,
    COUNT,
    EVENT,
    FS,
    Trace,
    fixture,
)
from openfreqbench.application.panel_protocol import file_sha
from openfreqbench.runners.control_audit import _local


@pytest.mark.parametrize("name", CASES)
def test_inputs_are_the_224_records(name):
    t, v, ref, _ = record(name)
    np.testing.assert_array_equal((t, v), fixture(name))
    assert ref[0] == (59.3 if name == "off_nominal" else 60)
    if name in ("ramp_down", "composite"):
        assert ref[-1] == pytest.approx(59.6)
    if name in ("phase_step", "sag"):
        assert np.all(ref == 60)


def test_reductions_and_continuous_phase():
    t, clean = fixture("nominal")
    _, decay, _, onset = record("decay")
    assert onset == EVENT
    np.testing.assert_array_equal(decay[:EVENT], clean[:EVENT])
    np.testing.assert_allclose(
        decay[EVENT::300] - clean[EVENT::300],
        0.15 * np.exp(-np.arange(7)),
    )
    _, chatter, _, onset = record("chatter")
    assert np.flatnonzero(clean != chatter).tolist() == [onset] == [2117]
    np.testing.assert_array_equal(
        record("noise")[1][:EVENT],
        fixture("composite")[1][:EVENT],
    )
    for name, end in (("fast_up", 64), ("fast_down", 56), ("step", 61)):
        _, v, f, _ = record(name)
        assert f[-1] == end
        np.testing.assert_array_equal(v[: EVENT + 1], clean[: EVENT + 1])
        cycles = 60 * t[EVENT] + np.cumsum((f[EVENT:-1] + f[EVENT + 1 :]) / (2 * FS))
        np.testing.assert_allclose(
            v[EVENT + 1 :],
            np.cos(2 * np.pi * cycles + 0.37),
            atol=1e-11,
        )


def test_no_free_rejection_and_strict_threshold():
    ref = np.full(COUNT, 60.0)
    hz = ref.copy()
    hz[:5] = [np.nan, 60.5, 59.5, 61, 500]
    valid = np.ones(COUNT, dtype=bool)
    valid[4] = False
    row = metrics(Trace(hz, valid), ref, slice(5))
    assert row["nonfinite"] == row["excluded_finite"] == 1
    assert row["over_ms"] == 0.1 and row["missing_ms"] == 0.2
    assert row["median_hz"] == 0.5 and row["peak_index"] == 3
    assert row["p95_hz"] == pytest.approx(0.95)
    gap = metrics(Trace(hz, ~np.ones_like(valid)), ref, WINDOWS["post"])
    assert gap["peak_hz"] is gap["over_ms"] is None
    assert gap["missing_ms"] == 200 and gap["usable"] == 0
    np.testing.assert_array_equal(
        np.concatenate([np.arange(COUNT)[w] for w in WINDOWS.values()]),
        np.arange(COUNT),
    )


def test_poles_and_global_indices():
    assert pole([2.1, -1.0], FS)["hz"] is None
    assert pole([2 * np.cos(2 * np.pi * 60 / FS), -1], FS)["hz"] == pytest.approx(60)
    v = np.arange(200)
    assert (
        _difference(np.maximum(0, v - 63), np.zeros_like(v), v % 64 < 3)[
            "first_difference"
        ]
        == 64
    )


@pytest.mark.parametrize(
    "name",
    ["nominal", "composite", "fast_up", "fast_down", "step"],
)
def test_registry_reproduction_and_batch_oracle(name):
    t, voltage, ref, _ = record(name)
    actual = _local("RLS", t, voltage)
    detail = _registry_probe(voltage, actual.hz)
    assert detail["last_update_at_probe"] == 2099
    baseline, _, _ = replay(voltage, full_history=False, complete_covariance=False)
    np.testing.assert_allclose(baseline, actual.hz, rtol=0, atol=1e-8)
    # Normal equations for all measured pairs plus the aged initial prior.
    changed, theta, bounded = replay(
        voltage,
        full_history=True,
        complete_covariance=True,
    )
    y = voltage[49::50]
    x = np.column_stack((y[1:-1], y[:-2]))
    scale = np.linalg.norm(x, axis=1) + 1e-12
    design = x / scale[:, None]
    target = y[2:] / scale
    prior = np.array([2 * np.cos(2 * np.pi * 60 / 200), -1.0])
    for n in (3, 10, 42, 80):
        weights = 0.99 ** np.arange(n - 3, -1, -1)
        xtw = design[: n - 2].T * weights
        precision = np.eye(2) * 0.99**n / 100
        expected = np.linalg.solve(
            precision + xtw @ design[: n - 2],
            precision @ prior + xtw @ target[: n - 2],
        )
        np.testing.assert_allclose(theta[n - 1], expected, rtol=0, atol=1e-11)
    assert metrics(actual, ref, WINDOWS["pre"])["missing_ms"] == 99.9
    assert metrics(Trace(changed), ref, WINDOWS["pre"])["missing_ms"] == 109.9
    assert metrics(Trace(changed), ref, WINDOWS["post"])["missing_ms"] == 0
    if name == "nominal":
        assert detail["limited_count"] > 0 and bounded == 0
        np.testing.assert_allclose(changed[1099:], 60, rtol=0, atol=1e-10)
    if name in ("fast_up", "step"):
        assert metrics(Trace(changed), ref, WINDOWS["post"])["over_ms"] > 150


def test_reconstruct_rejected_crossing():
    from scripts.outlier_zcd import _events

    for case, accepts in (("phase_step", True), ("phase_edge", False)):
        t, v, _, _ = record(case)
        observed = _local("ZeroCrossing", t, v)
        events, reconstructed, states = _events(v, True)
        crossing = next(e for e in events if e["index"] == 2014)
        assert crossing["accepted"] is accepts
        np.testing.assert_allclose(reconstructed, observed.hz, rtol=0, atol=1e-8)
        assert observed.valid[2014] and states[2014] == (2 if accepts else 1)


def test_nonfinite_baselines_fail_closed():
    from scripts.outlier_rls import historical

    _, v = fixture("nominal")
    expected = np.full(COUNT, 60.0)
    expected[EVENT] = np.nan
    with pytest.raises(ValueError, match="Nonfinite"):
        historical(None, v, expected)
    with pytest.raises(ValueError, match="Nonfinite"):
        _registry_probe(v, expected)


def test_refuses_existing_output(tmp_path):
    with pytest.raises(ValueError, match="new study"):
        run(tmp_path, tmp_path)


@pytest.mark.skipif(
    not os.getenv("OFB_P03_REPO"),
    reason="Requires pinned P03 checkout and panel extras",
)
def test_pinned_study(tmp_path):
    output = tmp_path / "study"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.outlier_audit",
            "--paper-repo",
            os.environ["OFB_P03_REPO"],
            "--output",
            str(output),
        ],
        check=True,
        cwd=Path(__file__).resolve().parents[1],
    )
    summary = json.loads((output / "study.json").read_text(encoding="utf-8"))
    assert file_sha(output / "metrics.csv") == summary["metrics_sha256"]
    with (output / "metrics.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 26 * len(RECORDS) * len(WINDOWS)
    for method in METHODS:
        assert (output / f"{method}.svg").exists()
        cases = summary["results"][method]["cases"]
        assert set(cases) == set(RECORDS)
        for case, result in cases.items():
            assert file_sha(output / result["file"]) == result["sha256"]
            if method == "tkeo" and case in CASES:
                expected = (
                    "match" if case in ("nominal", "phase_step", "sag") else "different"
                )
                assert result["comparison"]["result"] == expected
    composite = summary["results"]["rls"]["cases"]["composite"]["diagnostics"]
    assert composite["p03"]["samples"]["2106"]["output_hz"] == pytest.approx(
        1161.186126,
        abs=1e-5,
    )
    assert (output / "index.html").is_file()
