"""Regression checks for rank, pole and radius selection in the small solver."""

import ctypes as ct
import os
from pathlib import Path
import subprocess

import numpy as np
import pytest

from openfreqbench.application.panel_signals import generate


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    compiler = os.environ.get("SUBSPACE337_COMPILER")
    if not compiler:
        pytest.skip("Set SUBSPACE337_COMPILER to Zig or a C++ compiler")
    folder = tmp_path_factory.mktemp("poles")
    out = folder / ("poles.dll" if os.name == "nt" else "poles.so")
    src = folder / "probe.cpp"
    src.write_text(
        """
#include "prony_poles.hpp"
extern "C" double run(const double* u,int n,int p,double* a) {
    return ofb337::prony_poles(u,n,p,a);
}
""",
        encoding="utf8",
    )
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
            str(Path(__file__).resolve().parents[1] / "native"),
            str(src),
            "-o",
            str(out),
        ],
        check=True,
    )
    fn = ct.CDLL(str(out)).run
    fn.argtypes = [ct.POINTER(ct.c_double), ct.c_int, ct.c_int, ct.POINTER(ct.c_double)]
    fn.restype = ct.c_double
    return fn


def _basis(freqs, n=120, decay=None):
    if decay is None:
        decay = [1.0] * len(freqs)
    cols = []
    k = np.arange(n)
    for f, r in zip(freqs, decay, strict=True):
        z = r * np.exp(2j * np.pi * f * 1e-4)
        vals = z**k
        cols += [vals.real, vals.imag]
    q, _ = np.linalg.qr(np.column_stack(cols))
    u = np.zeros((n, 4), dtype=np.float64)
    u[:, : len(cols)] = q[:, : len(cols)]
    return np.ascontiguousarray(u)


def test_poles_match_numpy_for_separated_and_close_pairs(run):
    for freqs in ([57.0], [59.9, 60.12]):
        p = 2 * len(freqs)
        u = _basis(freqs)
        got = run(u.ctypes.data_as(ct.POINTER(ct.c_double)), len(u), p, None)
        assert np.isfinite(got)
        assert min(abs(got - f) for f in freqs) < 2e-5


def test_irregular_decay_and_rank_deficiency_are_finite_or_nan(run):
    u = _basis([55.0, 63.0], decay=[0.9998, 0.9994])
    got = run(u.ctypes.data_as(ct.POINTER(ct.c_double)), len(u), 4, None)
    assert np.isfinite(got) and abs(got - 55) < 1.55e-8
    rank_one = np.zeros((80, 4))
    rank_one[:, 0] = 1 / np.sqrt(80)
    got = run(rank_one.ctypes.data_as(ct.POINTER(ct.c_double)), len(rank_one), 4, None)
    assert np.isnan(got)
    rank_two = _basis([58.25])
    got = run(rank_two.ctypes.data_as(ct.POINTER(ct.c_double)), len(rank_two), 4, None)
    assert abs(got - 58.25) < 1.58e-8


def test_amplitude_reports_selected_larger_radius_pole(run):
    u = _basis([51.0, 68.0], decay=[0.9999, 0.9985])
    amp = ct.c_double()
    got = run(u.ctypes.data_as(ct.POINTER(ct.c_double)), len(u), 4, ct.byref(amp))
    assert abs(got - 51.0) < 1.51e-8
    assert amp.value == pytest.approx(0.9999, abs=1e-11, rel=0)


def test_p03_hard_trace_updates_match_numpy_lstsq_and_eigvals(run):
    for case, index, expected_hz in (
        ("F33-00", 3029, 92.3160969114109),
        ("N03-00", 5029, 13.1232234470),
    ):
        voltage = generate(case.split("-")[0], 0)[1]
        hankel = np.lib.stride_tricks.sliding_window_view(
            voltage[index - 332 : index + 1],
            168,
        ).copy()
        basis, singular, _ = np.linalg.svd(hankel, full_matrices=False)
        p = max(2, min(4, int(np.count_nonzero(singular > 1e-6 * singular[0]))))
        truncated = np.ascontiguousarray(basis[:, :p])
        padded = np.zeros((len(truncated), 4), dtype=np.float64)
        padded[:, :p] = truncated
        z = np.linalg.lstsq(truncated[:-1], truncated[1:], rcond=1e-6)[0]
        poles = np.linalg.eigvals(z.astype(np.complex128))
        candidates = [
            (float(np.angle(root) / (2 * np.pi * 1e-4)), float(abs(root)))
            for root in poles
            if 10 <= np.angle(root) / (2 * np.pi * 1e-4) <= 120
            and 0.5 <= abs(root) <= 1.5
        ]
        expected, _ = max(candidates, key=lambda item: item[1])
        amp = ct.c_double()
        actual = run(
            padded.ctypes.data_as(ct.POINTER(ct.c_double)),
            len(padded),
            p,
            ct.byref(amp),
        )
        assert abs(actual - expected) < 2e-8
        assert abs(actual - expected_hz) < 2e-8
        assert abs(amp.value - max(candidates, key=lambda item: item[1])[1]) < 2e-8
