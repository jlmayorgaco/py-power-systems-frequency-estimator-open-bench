"""Experimental fixed-geometry P03 solvers. No look-ahead or reduced precision.

The two-column Rayleigh-Ritz iteration uses strictly ordered float64 operations
and the BLAS dispatch of the pinned numerical runtime. A rejected update always
goes back through the corresponding original P03 core.
"""

from __future__ import annotations

import math

from numba import njit
import numpy as np
from scipy.linalg.lapack import dsyevr

DT = 1.0 / 10000
SIZES = {"prony": 333, "esprit": 167, "koopman": 250}
REASONS = ("accepted", "excitation", "gap", "residual", "boundary", "startup")
DITHER = 1e-9 * (np.arange(250, dtype=np.float64) / 250 - 0.5)


@njit(cache=True, nogil=True)
def weak_excitation(v):
    """Reject records with long stretches of effectively deterministic samples.

    A rank-two signal alone cannot qualify the smaller modes. Sparse-impulse
    windows can also make the original full ESPRIT SVD fail to converge.
    """
    peak = np.max(np.abs(v))
    if not np.isfinite(peak) or peak > 1e100 or peak < 1e-100:
        return True
    limit = 1e-5 * peak
    count = 0
    for i in range(len(v) - 4):
        diff = (v[i] + v[i + 4]) + 6 * v[i + 2] - 4 * (v[i + 1] + v[i + 3])
        if abs(diff) <= limit:
            count += 1
    return count * 2 >= len(v) - 4


@njit(cache=True, nogil=True)
def orthogonalize(q):
    for col in range(2):
        if col:
            cross = 0.0
            for i in range(q.shape[0]):
                cross += q[i, 0] * q[i, 1]
            for i in range(q.shape[0]):
                q[i, 1] -= cross * q[i, 0]
        norm = 0.0
        for i in range(q.shape[0]):
            norm += q[i, col] * q[i, col]
        if not np.isfinite(norm) or norm < 1e-26:
            return False
        scale = 1.0 / math.sqrt(norm)
        for i in range(q.shape[0]):
            q[i, col] *= scale
    return True


@njit(cache=True, nogil=True)
def rank_two(v, koopman):
    """Use the original data matrix, never a reconstruction or a timed hold."""
    if weak_excitation(v):
        return np.nan, 1
    n = len(v) // 2
    m = len(v) - n + (0 if koopman else 1)
    h = np.empty((n, m))
    for row in range(n):
        h[row, :] = v[row : row + m]
    q = np.empty((n, 2))
    q[:, 0] = h[:, 0]
    q[:, 1] = h[:, m // 2]
    if not orthogonalize(q):
        return np.nan, 2
    energy = np.sum(h * h)
    if not koopman:
        # A well separated leading pair alone cannot detect a singular tail.
        check = h @ h.T
        for i in range(n):
            check[i, i] -= 1e-12 * energy
        try:
            np.linalg.cholesky(check)
        except Exception:
            return np.nan, 1
    for _ in range(16):
        projected = h.T @ q
        step = h @ projected
        a = q.T @ step
        low = 0.5 * (a[0, 0] + a[1, 1] - math.hypot(a[0, 0] - a[1, 1], 2 * a[0, 1]))
        gap = low - max(0.0, energy - np.trace(a))
        if gap <= 1e-8 * energy:
            return np.nan, 2
        # The largest omitted eigenvalue is bounded by the remaining trace.
        r = step - q @ a
        if np.sum(r * r) <= (5e-14 * gap) ** 2:
            if koopman:
                # Y is the one-column shift of X. The reduced operator in
                # this basis is (Q.T Y)(X.T Q)(Q.T X X.T Q)^(-1).
                y = np.empty_like(h)
                for i in range(n):
                    y[i, :] = v[i + 1 : i + m + 1]
                left = (q.T @ y) @ projected
                right = a
            else:
                one = np.ascontiguousarray(q[:-1, :])
                two = np.ascontiguousarray(q[1:, :])
                right = one.T @ one
                left = one.T @ two
            # Both generalized 2x2 operators have the same trace and
            # determinant regardless of the side of the inverse.
            denom = right[0, 0] * right[1, 1] - right[0, 1] * right[1, 0]
            if denom < 1e-6 * np.trace(right) ** 2:
                return np.nan, 2
            tr = (
                left[0, 0] * right[1, 1]
                + left[1, 1] * right[0, 0]
                - left[0, 1] * right[1, 0]
                - left[1, 0] * right[0, 1]
            ) / denom
            det = (left[0, 0] * left[1, 1] - left[0, 1] * left[1, 0]) / denom
            disc = 4 * det - tr * tr
            if disc > 0:
                hz = math.atan2(math.sqrt(disc), tr) / (2 * math.pi * DT)
                if 40.0001 < hz < 79.9999:
                    return hz, 0
            return np.nan, 4
        q = step
        if not orthogonalize(q):
            return np.nan, 2
    return np.nan, 3


def prony(v, h):
    """Target the five largest eigenpairs and retain four only on a safe gap."""
    if weak_excitation(v):
        return np.nan, 1
    h[:] = np.lib.stride_tricks.sliding_window_view(v, h.shape[1])
    gram = h @ h.T
    if not np.isfinite(gram).all():
        return np.nan, 2
    n = len(gram)
    w, z, count, _, info = dsyevr(gram.T, range=b"I", il=n - 4, iu=n, overwrite_a=1)
    if info or count != 5 or not w[4] > 0:
        return np.nan, 2
    if (
        w[1] < 1e-8 * w[4]
        or w[1] - w[0] < 1e-9 * w[4]
        or w[3] < 0.0625 * w[4]
        or w[2] > 0.0625 * w[3]
    ):
        return np.nan, 2
    u = z[:, 4:0:-1]
    coeff = np.linalg.lstsq(u[:-1], u[1:], rcond=1e-6)[0]
    roots = np.linalg.eigvals(coeff.astype(np.complex128))
    # Competing low-frequency poles are sensitive to the squared condition
    # number of H H.T. Let the original SVD decide the entire update.
    hz = np.nan
    candidates = 0
    for root in roots:
        amp = abs(root)
        f = math.atan2(root.imag, root.real) / (2 * math.pi * DT)
        if (
            min(abs(amp - 0.5), abs(amp - 1.5)) < 1e-6
            or min(abs(f - 10), abs(f - 120)) < 1e-4
        ):
            return np.nan, 4
        if 0.0 < f < 180.0:
            candidates += 1
        if 0.5 <= amp <= 1.5 and 10 <= f <= 120:
            hz = f
    if not np.isfinite(hz) or candidates != 1:
        return np.nan, 4
    # A weak in-band tone under a stronger out-of-band interferer may be
    # the *only* accepted pole. It must also agree with the leading pair.
    top = coeff[:2, :2]
    tr = top[0, 0] + top[1, 1]
    disc = 4 * (top[0, 0] * top[1, 1] - top[0, 1] * top[1, 0]) - tr * tr
    if disc <= 0:
        return np.nan, 4
    dominant = math.atan2(math.sqrt(disc), tr) / (2 * math.pi * DT)
    if not abs(dominant - hz) <= 0.05:
        return np.nan, 4
    return hz, 0


def solve(name, window, h):
    if name == "prony":
        return prony(window, h)
    if name == "koopman":
        return rank_two(window + DITHER, True)
    if name == "esprit":
        return rank_two(window, False)
    raise ValueError("Unknown subspace method")
