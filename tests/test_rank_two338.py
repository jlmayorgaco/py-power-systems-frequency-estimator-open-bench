"""Numerical checks for the fixed-size rank-two P03 kernels."""

import ctypes as ct
import os
from pathlib import Path
import subprocess

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


def _reference(v, koopman):
    n = len(v) // 2
    if koopman:
        w = v + 1e-9 * (np.arange(len(v), dtype=np.float64) / len(v) - 0.5)
        h = np.lib.stride_tricks.sliding_window_view(w, n)[:n, :]
    else:
        h = np.lib.stride_tricks.sliding_window_view(v, n + 2)
    gram = h @ h.T
    _, u = np.linalg.eigh(gram)
    q = u[:, -2:]
    if koopman:
        y = np.lib.stride_tricks.sliding_window_view(w[1:], n)[:n, :]
        b = h.T @ q
        c = y.T @ q
        left, right = c.T @ b, b.T @ b
    else:
        a, b = q[:-1], q[1:]
        left, right = a.T @ b, a.T @ a
    roots = np.linalg.eigvals(np.linalg.solve(right, left))
    hz = [abs(np.angle(z)) * 10000 / (2 * np.pi) for z in roots]
    valid = [f for f in hz if 40 < f < 80]
    return min(valid, key=lambda f: abs(f - 60)) if valid else np.nan


@pytest.fixture(scope="module")
def kernel(tmp_path_factory):
    compiler = os.environ.get("SUBSPACE337_COMPILER")
    if not compiler:
        pytest.skip("set SUBSPACE337_COMPILER to Zig to compile the C++ kernel")
    folder = tmp_path_factory.mktemp("rank338")
    src = folder / "probe.cpp"
    src.write_text(
        '#include "rank_two.hpp"\nextern "C" double run(const double* v,int k,int* f){bool b;double x=ofb337::rank_two(v,k!=0,b);*f=b;return x;}\n',
        encoding="utf8",
    )
    lib = folder / "rank.dll" if os.name == "nt" else folder / "rank.so"
    subprocess.run(
        [
            compiler,
            *(["c++"] if Path(compiler).stem == "zig" else []),
            *([] if os.name == "nt" else ["-fPIC"]),
            "-std=c++17",
            "-O3",
            "-ffp-contract=off",
            "-fno-fast-math",
            "-shared",
            "-I",
            str(ROOT / "native"),
            str(src),
            "-o",
            str(lib),
        ],
        check=True,
    )
    fn = ct.CDLL(str(lib)).run
    fn.argtypes = [ct.POINTER(ct.c_double), ct.c_int, ct.POINTER(ct.c_int)]
    fn.restype = ct.c_double
    return fn


def _call(fn, v, koopman):
    arr = np.ascontiguousarray(v, dtype=np.float64)
    fallback = ct.c_int()
    val = fn(
        arr.ctypes.data_as(ct.POINTER(ct.c_double)),
        int(koopman),
        ct.byref(fallback),
    )
    return val, bool(fallback.value)


@pytest.mark.parametrize("koopman", [False, True])
def test_rank_two_matches_numpy_for_tone_and_startup_padding(kernel, koopman):
    n = 250 if koopman else 167
    t = np.arange(n) / 10000
    rng = np.random.default_rng(338)
    for gain in (1.0, 0.37):
        v = np.zeros(n)
        v[8:] = gain * np.sin(
            2 * np.pi * 59.93 * t[8:] + 0.2,
        ) + 2e-3 * rng.standard_normal(n - 8)
        got, fallback = _call(kernel, v, koopman)
        ref = _reference(v, koopman)
        assert not fallback
        assert np.isfinite(got) and np.isfinite(ref)
        assert abs(got - ref) <= 1e-8 + 1e-10 * abs(ref)


@pytest.mark.parametrize("koopman", [False, True])
def test_rank_two_rejects_degenerate_and_reports_out_of_band(kernel, koopman):
    n = 250 if koopman else 167
    zeros, fb = _call(kernel, np.zeros(n), koopman)
    assert fb and np.isnan(zeros)
    t = np.arange(n) / 10000
    v = np.sin(2 * np.pi * 30 * t) + 2e-3 * np.random.default_rng(338).standard_normal(
        n,
    )
    out, fb = _call(kernel, v, koopman)
    assert not fb and np.isnan(out)
