"""Adversarial checks for the experimental Prony solver and timing harness."""

from __future__ import annotations

import math

import numpy as np
import pytest
from scipy import linalg as scipy_linalg
from scripts import bench275
from scripts.prony275 import PronyWorkspace, solve_frame
from threadpoolctl import threadpool_limits


@pytest.fixture(autouse=True)
def _one_thread():
    with threadpool_limits(limits=1):
        yield


@pytest.mark.parametrize("method", ["svd", "scipy-svd", "gram-eigh"])
def test_future_invalid_sample_cannot_erase_past_or_extend_a_hold(method):
    # The first 7 samples are outside even the first window [7, 339].
    x = np.cos(2 * np.pi * 60 * np.arange(687) / 10_000)
    x[:7] = np.nan
    prefix = bench275.stream(x[:340], method)
    x[340] = np.nan
    x.flags.writeable = False
    hz, radius = bench275.stream(x, method)
    np.testing.assert_array_equal(hz[:340], prefix[0])
    np.testing.assert_array_equal(radius[:340], prefix[1])

    # The bad sample enters at 349, leaves at 679. The last hold is partial.
    valid = np.zeros(len(x), dtype=bool)
    valid[339:349] = True
    valid[679:] = True
    np.testing.assert_array_equal(np.isnan(hz), ~valid)
    np.testing.assert_allclose(hz[valid], 60.0, atol=1e-8, rtol=0)
    np.testing.assert_allclose(radius[valid], 1.0, atol=1e-10, rtol=0)
    np.testing.assert_array_equal(radius[~valid], 0.0)


@pytest.mark.parametrize(
    ("spectrum", "rank"),
    [
        ([1.0, 0.0, 0.0, 0.0], 2),
        ([1.0, 0.5, 1e-6, 0.0], 2),
        ([1.0, 0.5, np.nextafter(1e-6, np.inf), 0.0], 3),
        ([1.0, 0.5, 0.25, 0.125, 0.0625], 4),
    ],
)
@pytest.mark.parametrize("method", ["svd", "scipy-svd"])
def test_strict_relative_cutoff_rank_floor_and_order_cap(
    monkeypatch,
    method,
    spectrum,
    rank,
):
    calls = []

    def svd(matrix, *, full_matrices):
        calls.append((matrix.shape, full_matrices))
        values = np.zeros(166)
        values[: len(spectrum)] = 8 * np.asarray(spectrum)
        return np.eye(166), values, None

    def eigenvalues(shift):
        assert shift.dtype == np.complex128
        assert shift.shape == (rank, rank)
        return np.zeros(rank, dtype=complex)

    backend = scipy_linalg if method == "scipy-svd" else np.linalg
    monkeypatch.setattr(backend, "svd", svd)
    monkeypatch.setattr(backend, "eigvals", eigenvalues)
    hz, radius = PronyWorkspace(333, 166, 4, method).solve(np.ones(333), 1e-4)
    assert calls == [((166, 168), False)]
    assert np.isnan(hz) and radius == -1.0


@pytest.mark.parametrize("method", ["svd", "scipy-svd", "gram-eigh"])
def test_first_equal_radius_wins_even_when_it_has_higher_frequency(monkeypatch, method):
    # Both eligible roots have exactly radius 0.5. The larger radii are ineligible.
    roots = np.array([1.6 + 0.6j, 0.9 - 0.2j, 0.3 + 0.4j, 0.4 + 0.3j])
    backend = scipy_linalg if method == "scipy-svd" else np.linalg
    monkeypatch.setattr(backend, "eigvals", lambda _: roots)
    window = np.random.default_rng(275).normal(size=333)
    hz, radius = PronyWorkspace(333, 166, 4, method).solve(window, 0.002)
    assert radius == 0.5
    assert hz == pytest.approx(math.atan2(0.4, 0.3) / (2 * math.pi * 0.002))


@pytest.mark.parametrize(
    ("method", "op"),
    [("svd", "svd"), ("scipy-svd", "svd"), ("gram-eigh", "eigh")],
)
def test_lapack_exception_is_not_an_early_success_or_a_stale_pole(
    monkeypatch,
    method,
    op,
):
    def abort(*args, **kwargs):
        raise np.linalg.LinAlgError("injected failure")

    workspace = PronyWorkspace(333, 166, 4, method)
    t = np.arange(333) / 10_000
    assert workspace.solve(np.cos(2 * np.pi * 60 * t), 1e-4)[0] == pytest.approx(60)
    with monkeypatch.context() as guard:
        backend = scipy_linalg if method == "scipy-svd" else np.linalg
        guard.setattr(backend, op, abort)
        with pytest.raises(np.linalg.LinAlgError, match="injected failure"):
            workspace.solve(np.ones(333), 1e-4)
    assert workspace.solve(np.cos(2 * np.pi * 83 * t), 1e-4)[0] == pytest.approx(83)


def test_reused_storage_cannot_silently_change_benchmark_method():
    workspace = PronyWorkspace(333, 166, 4, "gram-eigh")
    with pytest.raises(ValueError, match="factorization"):
        solve_frame(
            np.ones(333),
            1e-4,
            166,
            4,
            workspace=workspace,
            factorization="svd",
        )


@pytest.mark.parametrize("reuse", [False, True])
@pytest.mark.parametrize("copy", [False, True])
def test_timing_labels_describe_real_memory_operations(monkeypatch, reuse, copy):
    # Keep references live, so Python cannot reuse a deallocated object's ID.
    frames, matrices = [], []

    def observe(workspace, frame, dt):
        frames.append(frame)
        matrices.append(workspace.hankel)
        return 60.0, 1.0

    monkeypatch.setattr(PronyWorkspace, "solve", observe)
    x = np.arange(361, dtype=float)
    bench275.stream(x, "svd", copy_frames=copy, reuse_workspace=reuse)
    assert len(frames) == 3
    for frame, end in zip(frames, [339, 349, 359], strict=True):
        np.testing.assert_array_equal(frame, x[end - 332 : end + 1])
        assert bool(np.shares_memory(x, frame)) is not copy
    assert len({id(h) for h in matrices}) == (1 if reuse else 3)


def test_invalid_or_changed_pole_never_counts_as_a_valid_timing_match():
    hz = np.array([np.nan, 60.0, 60.0])
    radius = np.array([0.0, 1.0, 1.0])
    ref = hz, radius
    for candidate in (np.array([np.inf, 60.0, 60.0]), np.array([np.nan, 60.0, 83.0])):
        assert not bench275.frequency_equivalent(hz, candidate)["matches"]
        assert not bench275.equivalent(ref, (candidate, radius))["matches"]
    # Frequency agreement alone can hide a different pole.
    assert not bench275.equivalent(ref, (hz, radius * 0.99))["matches"]


def test_timing_pairs_cover_both_orders_and_each_candidate_once_per_round():
    names = ("svd", "gram-eigh")
    schedule = bench275.interleaved(5, names)
    rounds = [tuple(name for rep, name in schedule if rep == i) for i in range(5)]
    assert len(schedule) == 10
    assert sorted((rounds.count(names), rounds.count(names[::-1]))) == [2, 3]


def test_worker_refuses_split_blas_thread_budgets(monkeypatch):
    # NumPy and SciPy can load independent BLAS implementations.
    pools = [
        {"user_api": "blas", "num_threads": 1},
        {"user_api": "blas", "num_threads": 2},
    ]
    monkeypatch.setattr(bench275, "threadpool_info", lambda: pools)
    with pytest.raises(RuntimeError, match="BLAS"):
        bench275._worker((np.zeros(340), "scipy-svd", 1))
