"""Regression and negative controls for P03 subspace acceleration."""

from __future__ import annotations

from copy import deepcopy
from importlib import import_module

import numpy as np
import pytest

from openfreqbench.application.panel_signals import generate

pytest.importorskip("numba")
fast = import_module("scripts.subspace244")
engine = import_module("scripts.subspace_backend244")


@pytest.mark.parametrize("carrier", [200, 1000])
def test_a_weak_in_band_pole_must_not_win_by_default(carrier):
    t = np.arange(333) * fast.DT
    v = np.cos(2 * np.pi * t * carrier) + 0.00011 * np.cos(2 * np.pi * t * 60)
    _, reason = fast.prony(v, np.empty((166, 168)))
    assert reason != 0


@pytest.mark.parametrize("block,stop", [(14, 7359), (47, 5839)])
def test_sparse_history_cannot_be_certified_using_the_leading_pair(block, stop):
    voltage = generate("N03", block)[1]
    assert fast.rank_two(voltage[stop - 166 : stop + 1], False)[1] != 0
    record = dict(method="esprit", source="P03", index=stop, error="ValueError")
    engine.validate_failures("N03", block, [record])
    for bad in ([], [dict(record, index=stop - 10)], [dict(record, source="adapter")]):
        with pytest.raises(ValueError, match="provenance"):
            engine.validate_failures("N03", block, bad)


def test_explicit_spectrum_guards_and_nonfinite_input():
    t = fast.DT * np.arange(333)
    for v in (np.zeros_like(t), np.sin(2 * np.pi * 60 * t), np.full(333, 1e190)):
        assert fast.prony(v, np.empty((166, 168)))[1] != 0
    for v in (t.astype("f4"), np.full_like(t, np.nan), np.ma.masked_all(333)):
        with pytest.raises(ValueError, match="observations"):
            engine.Sliding("esprit").step_vectorized(v)
    with pytest.raises(ValueError, match="time grid"):
        engine.Sliding("prony").estimate(t * 2, t)


@pytest.mark.parametrize("name", ["esprit", "koopman", "prony"])
def test_accepted_solutions_against_full_svd(name):
    n = fast.SIZES[name]
    accepted = 0
    x = generate("F34", 0)[1]
    for end in (2569, 2989, 3029, 4509, 6819):
        v = x[end - n + 1 : end + 1]
        got, reason = fast.solve(name, v, np.empty((n // 2, n - n // 2 + 1)))
        if reason:
            continue
        accepted += 1
        if name == "koopman":
            h = np.lib.stride_tricks.sliding_window_view(v + fast.DITHER, 126).copy()
            u, s, vh = np.linalg.svd(h[:, :-1], full_matrices=False)
            k = u[:, :2].T @ h[:, 1:] @ vh[:2].T @ np.diag(1 / s[:2])
        else:
            h = np.lib.stride_tricks.sliding_window_view(v, n - n // 2 + 1).copy()
            u = np.linalg.svd(h, full_matrices=False)[0][
                :,
                : 4 if name == "prony" else 2,
            ]
            k = np.linalg.lstsq(u[:-1], u[1:], rcond=1e-6)[0]
        poles = np.linalg.eigvals(k.astype(np.complex128))
        frequencies = np.angle(poles) / (2 * np.pi * fast.DT)
        if name == "prony":
            keep = (
                (frequencies >= 10)
                & (frequencies <= 120)
                & (abs(poles) >= 0.5)
                & (abs(poles) <= 1.5)
            )
            expected = frequencies[keep][np.argmax(abs(poles[keep]))]
        else:
            expected = max(abs(frequencies))
        np.testing.assert_allclose(got, expected, atol=1e-8, rtol=1e-10)
    assert accepted >= 2


@pytest.mark.parametrize(
    "name,first",
    [("prony", 339), ("esprit", 169), ("koopman", 0)],
)
def test_chunk_boundaries_copy_history_and_do_not_advance_updates(
    monkeypatch,
    name,
    first,
):
    def probe(name, v, h):
        return 50 + v[-1], 0

    monkeypatch.setattr(fast, "solve", probe)
    monkeypatch.setattr(engine, "original", lambda name, v, h: 50 + v[-1])
    voltage = np.linspace(0.1, 1, 802)
    expected = engine.Sliding(name).step_vectorized(voltage)
    assert np.isnan(expected[:first]).all()
    assert (
        expected[first] == 50 + voltage[first]
        and expected[first + 9] == expected[first]
    )
    obj = engine.Sliding(name)
    parts = [
        obj.step_vectorized(v)
        for v in np.split(voltage[:505], [0, 1, 6, 77, 159, 171, 334, 402])
    ]
    branch = deepcopy(obj)
    parts.append(obj.step_vectorized(voltage[505:]))
    assert np.array_equal(np.concatenate(parts), expected, equal_nan=True)
    altered = voltage.copy()
    altered[505:] *= -1
    alternate = engine.Sliding(name).step_vectorized(altered)
    np.testing.assert_equal(branch.step_vectorized(altered[505:]), alternate[505:])


def test_invalid_prony_clears_while_esprit_holds(monkeypatch):
    monkeypatch.setattr(fast, "solve", lambda name, v, h: (np.nan, 2))
    for name, idx in (("prony", 339), ("esprit", 169)):
        seq = iter((61.0, np.nan))
        monkeypatch.setattr(engine, "original", lambda *args, seq=seq: next(seq))
        result = engine.Sliding(name).step_vectorized(np.ones(idx + 11))
        assert result[idx] == 61
        if name == "prony":
            assert np.isnan(result[-1])
        else:
            assert result[-1] == 61
