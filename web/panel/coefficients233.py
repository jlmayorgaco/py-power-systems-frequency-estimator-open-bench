"""Prepare the P03 frequency filters once, in the requesting numeric runtime."""

from __future__ import annotations

import numpy as np


def parameters(name, estimator):
    if name == "ipdft":
        parts = [
            [estimator.sz, estimator.k_nom, estimator.res, estimator.nominal_f],
            estimator.basis_real.ravel(),
            estimator.basis_imag.ravel(),
        ]
        method, count = 1, 2002
    elif name == "tft":
        parts = [
            [estimator.N, estimator.w_nom],
            estimator.h0_real,
            estimator.h0_imag,
            estimator.h1_real,
            estimator.h1_imag,
        ]
        method, count = 2, 1334
    else:
        raise ValueError("Unknown P03 block kernel")
    values = np.concatenate(parts).astype(np.float64, copy=False)
    if values.shape != (count,) or not np.isfinite(values).all():
        raise ValueError("Unexpected filter coefficients")
    return method, values
