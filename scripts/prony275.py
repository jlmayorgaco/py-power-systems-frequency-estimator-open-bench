"""Opt-in Prony frame solver experiments for issue #275.

The historical estimator builds a Hankel matrix from each causal window and
selects a positive in-band pole by maximum radius. The default here remains the
portable SVD implementation; ``gram-eigh`` is an explicit experiment.
"""

from __future__ import annotations

import math

import numpy as np
from scipy import linalg

FACTORIZATIONS = ("svd", "scipy-svd", "gram-eigh")


class PronyWorkspace:
    """Reusable storage for one fixed Prony window and model order.

    ``solve`` accepts each causal frame in oldest-to-newest sample order. The
    caller owns scheduling and held-output timestamps, matching P03's stride-10
    update points. Failed/nonfinite windows return ``(nan, 0.0)`` as P03 does.
    Linear algebra exceptions propagate unchanged.
    """

    def __init__(
        self,
        window_size: int,
        L: int,
        order: int,
        factorization: str = "svd",
    ):
        if type(window_size) is not int or type(L) is not int or type(order) is not int:
            raise ValueError("window_size, L, and order must be integers")
        if window_size < 2 * order or not 1 <= L < window_size:
            raise ValueError("invalid Hankel dimensions")
        if order < 2:
            raise ValueError("order must be at least 2")
        if factorization not in FACTORIZATIONS:
            raise ValueError(f"factorization must be one of {FACTORIZATIONS}")
        self.window_size = window_size
        self.L = L
        self.order = order
        self.factorization = factorization
        self.cols = window_size - L + 1
        self.hankel = np.empty((L, self.cols), dtype=np.float64)
        self.gram = (
            np.empty((L, L), dtype=np.float64) if factorization == "gram-eigh" else None
        )

    def solve(self, buffer: np.ndarray, dt: float) -> tuple[float, float]:
        if np.ma.isMaskedArray(buffer) or np.asarray(buffer).dtype.kind not in "fiu":
            raise ValueError("Expected unmasked real samples")
        x = np.asarray(buffer, dtype=np.float64)
        if x.ndim != 1 or len(x) != self.window_size:
            raise ValueError("buffer must be a one-dimensional complete window")
        if not np.isfinite(dt) or dt <= 0:
            raise ValueError("dt must be finite and positive")
        if not np.isfinite(x).all():
            return np.nan, 0.0
        # Same row/column orientation as _prony_svd_core: samples start at row i.
        for i in range(self.L):
            self.hankel[i, :] = x[i : i + self.cols]
        H = self.hankel
        if self.factorization in ("svd", "scipy-svd"):
            if self.factorization == "scipy-svd":
                # Pinned P03 Numba uses SciPy's LAPACK wrappers.
                U, singular, _ = linalg.svd(H, full_matrices=False)
                solve_lstsq = linalg.lstsq
                solve_eigvals = linalg.eigvals
            else:
                U, singular, _ = np.linalg.svd(H, full_matrices=False)
                solve_lstsq = np.linalg.lstsq
                solve_eigvals = np.linalg.eigvals
            if len(singular) == 0 or singular[0] <= 0.0:
                return np.nan, 0.0
            p_eff = int(np.count_nonzero(singular > 1e-6 * singular[0]))
            basis = U[:, : max(2, min(self.order, p_eff))]
        else:
            solve_lstsq = np.linalg.lstsq
            solve_eigvals = np.linalg.eigvals
            # For full row rank reduction, left singular vectors are eigenvectors
            # of H Hᵀ and singular-value ratios are square roots of eigenvalue ratios.
            np.matmul(H, H.T, out=self.gram)
            values, vectors = np.linalg.eigh(self.gram)
            largest = float(values[-1])
            if largest <= 0.0:
                return np.nan, 0.0
            # Clip tiny negative roundoff before applying the historical 1e-6 SVD cutoff.
            p_eff = int(np.count_nonzero(values > largest * 1e-12))
            rank = min(self.order, p_eff)
            basis = vectors[:, -rank:] if rank else vectors[:, :0]
        if self.factorization == "gram-eigh" and basis.shape[1] < 2:
            # Preserve the historical minimum-rank behavior without Gram noise.
            basis = np.linalg.svd(H, full_matrices=False)[0][:, :2]
        U1 = np.ascontiguousarray(basis[:-1, :])
        U2 = np.ascontiguousarray(basis[1:, :])
        if self.factorization == "scipy-svd":
            Z, _, _, _ = solve_lstsq(U1, U2, cond=1e-6)
        else:
            Z, _, _, _ = solve_lstsq(U1, U2, rcond=1e-6)
        roots = solve_eigvals(Z.astype(np.complex128))
        best_amp = -1.0
        best_f = np.nan
        for root in roots:
            radius = abs(root)
            if radius < 0.5 or radius > 1.5:
                continue
            phase = math.atan2(root.imag, root.real)
            if phase <= 0.0:
                continue
            hz = phase / (2.0 * math.pi * dt)
            if 10.0 <= hz <= 120.0 and radius > best_amp:
                best_amp, best_f = radius, hz
        return float(best_f), float(best_amp)


def solve_frame(
    buffer: np.ndarray,
    dt: float,
    L: int,
    order: int,
    *,
    workspace: PronyWorkspace | None = None,
    factorization: str | None = None,
) -> tuple[float, float]:
    """Solve one window, optionally reusing a workspace's matrix allocations."""
    if workspace is None:
        expected = PronyWorkspace(len(buffer), L, order, factorization or "svd")
    else:
        expected = workspace
        if factorization is not None and factorization != workspace.factorization:
            raise ValueError("factorization does not match workspace")
    if (expected.window_size, expected.L, expected.order) != (len(buffer), L, order):
        raise ValueError("workspace dimensions do not match requested frame")
    return expected.solve(buffer, dt)
