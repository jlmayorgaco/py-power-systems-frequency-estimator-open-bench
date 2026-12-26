"""Capture and compare Q1 Python, native, Node and browser wire outputs."""

from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time

import numpy as np
import psutil

from openfreqbench.adapters.stream import NativeStream
from openfreqbench.estimators.monophasic.f1_kalman.ekf_freq import EKFFreqEstimator
from openfreqbench.estimators.monophasic.f3_recursive.zero_crossing import (
    ZeroCrossingEstimator,
)

ROOT = Path(__file__).resolve().parents[1]
TOL = {1: 1e-7, 2: 1e-6}
ORIGIN = -0.3
SCENARIOS = ("steady", "ramp", "jump", "sag")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def b64(data):
    return base64.b64encode(data).decode("ascii")


def capture():
    rng = np.random.default_rng(239)
    t = (np.arange(8001) - 3000) / 10000
    p = np.maximum(t, 0)
    out = {}
    for scenario in SCENARIOS:
        ramp = -2 if scenario == "ramp" else 0
        phase = 2 * np.pi * (60 * t + 0.5 * ramp * p * p) + 0.37
        if scenario == "jump":
            phase += (t >= 0) * np.pi / 4
        v = np.cos(phase)
        if scenario == "sag":
            v[t >= 0] *= 0.75
        v += 0.002 * (rng.random(len(t)) - 0.5)
        out[scenario] = np.asarray(v, dtype="<f8")
    return out


def compare(actual, expected, method):
    if len(actual) != 4 or len(expected) != 4:
        raise ValueError("Invalid wire dimensions")
    ta, ha, va, ca = actual
    te, he, ve, ce = expected
    if any(a.shape != b.shape for a, b in zip(actual, expected, strict=True)):
        raise ValueError("Wire dimensions differ")
    if any(a.ndim != 1 for a in actual) or len(ta) == 0 or len(ta) > 65536:
        raise ValueError("Invalid canonical wire dimensions")
    if not np.isfinite(te).all() or not np.isfinite(he).all():
        raise ValueError("Nonfinite reference values")
    if not np.isin(ve, (0, 1)).all():
        raise ValueError("Invalid reference mask")
    if not np.isin(ce, (0, 1, 4) if method == 1 else (1,)).all():
        raise ValueError("Invalid decision code")
    if not np.allclose(te, ORIGIN + np.arange(len(te)) / 10000, atol=1e-15, rtol=0):
        raise ValueError("Unexpected reference clock")
    if not np.array_equal(va, ve) or not np.array_equal(ca, ce):
        raise ValueError("Mask or decision mismatch")
    if not np.isfinite(ta).all() or not np.isfinite(ha).all():
        raise ValueError("Nonfinite wire values")
    if not np.array_equal(np.isfinite(ha), np.isfinite(he)):
        raise ValueError("Nonfinite positions differ")
    dt = float(np.max(np.abs(ta - te)))
    dh = float(np.max(np.abs(ha - he)))
    if dt > 1e-15 or dh > TOL[method]:
        raise ValueError(f"Numeric mismatch: {dt=}, {dh=}")
    window = max(
        float(np.sqrt(np.mean((ha[i : i + 100] - he[i : i + 100]) ** 2)))
        for i in range(0, len(ha), 100)
    )
    return dict(max_time_error_s=dt, max_sample_error_hz=dh, max_window_rmse_hz=window)


def unpack(encoded):
    return tuple(
        np.frombuffer(base64.b64decode(s), dtype=dtype)
        for s, dtype in zip(encoded, ("<f8", "<f8", "u1", "u1"), strict=True)
    )


def python_reference(v, method):
    model = ZeroCrossingEstimator() if method == 1 else EKFFreqEstimator()
    values, valid = [], []
    for i, x in enumerate(v):
        r = model.update(float(x), ORIGIN + i / 10000)
        values.append(r.frequency_hz)
        valid.append(r.valid)
    return np.asarray(values), np.asarray(valid)


def monitored(command, env):
    """Sample the Node/browser process tree while draining its output."""
    proc = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        text=True,
        encoding="utf8",
    )
    stop = threading.Event()
    peak = [0]

    def sample():
        while not stop.is_set():
            total = 0
            try:
                parent = psutil.Process(proc.pid)
                for child in [parent, *parent.children(recursive=True)]:
                    with contextlib.suppress(psutil.NoSuchProcess, psutil.AccessDenied):
                        total += child.memory_info().rss
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
            peak[0] = max(peak[0], total)
            stop.wait(0.02)

    thread = threading.Thread(target=sample, daemon=True)
    thread.start()
    try:
        stdout, stderr = proc.communicate(timeout=180)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        raise
    finally:
        stop.set()
        thread.join()
    if proc.returncode:
        raise RuntimeError(f"Runtime failed: {stderr}")
    return stdout, peak[0]


def load_modules(manifest):
    spec = json.loads(manifest.read_text(encoding="utf8"))
    if (
        spec.get("schema") != "ofb-wire-v2"
        or not isinstance(spec.get("modules"), dict)
        or set(spec["modules"]) != {"portable", "simd"}
    ):
        raise ValueError("Complete portable and SIMD manifest required")
    modules = {}
    for name, m in spec["modules"].items():
        if (
            not isinstance(m, dict)
            or not isinstance(m.get("sha256"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", m["sha256"])
            or type(m.get("bytes")) is not int
            or m["bytes"] <= 0
            or m.get("file") != f"{name}.{m['sha256'][:16]}.wasm"
        ):
            raise ValueError("Invalid module descriptor")
        data = (manifest.parent / m["file"]).read_bytes()
        if digest(data) != m["sha256"] or len(data) != m["bytes"]:
            raise ValueError("Stale or corrupt module")
        modules[name] = data
    return spec, modules


def run(library, manifest, output, playwright):
    if not np.little_endian:
        raise RuntimeError("Little-endian host required")
    spec, modules = load_modules(manifest)
    output.mkdir(parents=True, exist_ok=False)
    # Negative control: a one-sample shift must fail the same comparator.
    fixture = (
        np.arange(10, dtype=float),
        np.arange(10, dtype=float),
        np.ones(10, dtype=np.uint8),
        np.ones(10, dtype=np.uint8),
    )
    shifted = (fixture[0], np.roll(fixture[1], 1), fixture[2], fixture[3])
    try:
        compare(shifted, fixture, 1)
    except ValueError:
        pass
    else:
        raise RuntimeError("Shifted negative control passed")
    samples = capture()
    jobs, refs, labels, python_stats, native_stats = [], [], [], [], []
    for scenario, v in samples.items():
        (output / f"{scenario}.f64le").write_bytes(v.tobytes())
        for method in (1, 2):
            name = ("ZeroCrossing", "EKF_Freq")[method - 1]
            start = time.perf_counter()
            native = NativeStream(library, name, ORIGIN)
            cold = time.perf_counter() - start
            start = time.perf_counter()
            copy = v.copy()
            copy_s = time.perf_counter() - start
            start = time.perf_counter()
            for _ in range(10):
                native.reset()
                expected = native.push(copy)
            warm = time.perf_counter() - start
            mem = psutil.Process().memory_info()
            native_stats.append(
                dict(
                    scenario=scenario,
                    method=name,
                    cold_ms=cold * 1000,
                    copy_ms=copy_s * 1000,
                    warm_ms=warm * 1000,
                    warm_samples=10 * len(v),
                    process_peak_bytes=getattr(mem, "peak_wset", mem.rss),
                ),
            )
            native.reset()
            again = native.push(v)
            compare(again, expected, method)
            start = time.perf_counter()
            pyhz, pymask = python_reference(v, method)
            elapsed = time.perf_counter() - start
            if pyhz.shape != v.shape or not np.isfinite(pyhz).all():
                raise ValueError("Python reference has missing or nonfinite values")
            if not np.array_equal(pymask, expected[2]):
                raise ValueError(f"Python mask mismatch {scenario} {name}")
            err = float(np.max(np.abs(pyhz - expected[1])))
            if err > TOL[method]:
                raise ValueError(f"Python numeric mismatch {scenario} {name}: {err}")
            python_stats.append(
                dict(scenario=scenario, method=name, max_error_hz=err, wall_s=elapsed),
            )
            for mod, data in modules.items():
                labels.append((scenario, method, mod))
                refs.append(expected)
                jobs.append(
                    dict(
                        module64=b64(data),
                        input64=b64(v.tobytes()),
                        origin=ORIGIN,
                        method=method,
                        expectedDigest=spec["modules"][mod]["sha256"],
                        actualDigest=digest(data),
                    ),
                )
    if len(jobs) != len(SCENARIOS) * len(TOL) * len(modules) or len(set(labels)) != len(
        jobs,
    ):
        raise ValueError("Incomplete or duplicate parity jobs")
    jobpath = output / "jobs.json"
    jobpath.write_text(json.dumps(jobs), encoding="utf8")
    # Each cold probe gets a new Node process and, for browsers, a new
    # Playwright launch/profile. OS and browser-binary caches remain in scope.
    cold_rows = []
    env = os.environ.copy()
    if playwright:
        env["PLAYWRIGHT_PATH"] = str(playwright.resolve())
    rows = []
    for runtime in ("node", "chromium", "firefox"):
        stdout, peak = monitored(
            [
                "node",
                str(ROOT / "scripts/parity239.cjs"),
                str(jobpath.resolve()),
                runtime,
            ],
            env,
        )
        results = json.loads(stdout)
        if len(results) != len(refs):
            raise ValueError("Incomplete runtime results")
        for label, expected, result in zip(labels, refs, results, strict=True):
            scenario, method, module = label
            metrics = compare(unpack(result.pop("arrays")), expected, method)
            rows.append(
                dict(
                    runtime=runtime,
                    scenario=scenario,
                    method=method,
                    module=module,
                    **metrics,
                    sampled_tree_peak_rss_bytes=peak,
                    **result,
                ),
            )
        for index, (label, expected) in enumerate(zip(labels, refs, strict=True)):
            one = output / f"cold-{runtime}-{index}.json"
            one.write_text(json.dumps([jobs[index]]), encoding="utf8")
            start = time.perf_counter()
            cold_stdout, cold_peak = monitored(
                [
                    "node",
                    str(ROOT / "scripts/parity239.cjs"),
                    str(one.resolve()),
                    runtime,
                    "single",
                ],
                env,
            )
            process_ms = (time.perf_counter() - start) * 1000
            cold_result = json.loads(cold_stdout)
            if len(cold_result) != 1:
                raise ValueError("Cold probe returned incomplete result")
            metrics = compare(unpack(cold_result[0].pop("arrays")), expected, label[1])
            cold_rows.append(
                dict(
                    runtime=runtime,
                    scenario=label[0],
                    method=label[1],
                    module=label[2],
                    fresh_process_startup_ms=process_ms,
                    sampled_tree_peak_rss_bytes=cold_peak,
                    cache_scope="new runtime process; fresh Playwright profile for browser; OS caches retained",
                    **metrics,
                    **cold_result[0],
                ),
            )
    report = dict(
        schema="parity239-v1",
        origin_s=ORIGIN,
        fs_hz=10000,
        tolerances_hz=TOL,
        native_sha256=digest(library.read_bytes()),
        modules=spec["modules"],
        input_sha256={k: digest(v.tobytes()) for k, v in samples.items()},
        python=python_stats,
        native=native_stats,
        results=rows,
        cold_process_probes=cold_rows,
    )
    (output / "report.json").write_text(
        json.dumps(report, indent=2, allow_nan=False),
        encoding="utf8",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--native", type=Path, required=True)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--playwright", type=Path)
    a = p.parse_args()
    run(a.native, a.manifest, a.output, a.playwright)
