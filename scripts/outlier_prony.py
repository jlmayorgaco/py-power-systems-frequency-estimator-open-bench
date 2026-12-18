"""Independent, single-index Prony diagnostics for the 224 audit.

The two estimators publish on different schedules. Reconstructions preserve
their respective frame endpoints and numerical procedures.
"""

from __future__ import annotations

import numpy as np

FS = 10_000.0
P03_WINDOW = 333
REGISTRY_WINDOW = 512


def _frame(voltage: np.ndarray, end: int, length: int) -> np.ndarray:
    if end < length - 1:
        raise ValueError("Index precedes a complete analysis window")
    return voltage[end - length + 1 : end + 1]


def _energies(frame: np.ndarray, poles: np.ndarray) -> list[float]:
    """Joint least-squares coefficient power for the complex exponential basis.

    Columns are normalized before fitting. Individual powers are not additive
    when columns are nonorthogonal.
    """
    if not len(poles):
        return []
    n = np.arange(len(frame))
    basis = poles[None, :] ** n[:, None]
    norms = np.linalg.norm(basis, axis=0)
    safe = np.where(norms > 0, norms, 1.0)
    coeff = np.linalg.lstsq(basis / safe, frame, rcond=1e-10)[0]
    return (np.abs(coeff) ** 2).astype(float).tolist()


def _p03(frame: np.ndarray, order: int = 4) -> dict:
    length = len(frame)
    rows = length // 2
    hankel = np.ascontiguousarray(
        np.lib.stride_tricks.sliding_window_view(frame, length - rows + 1),
    )
    u, singular, _ = np.linalg.svd(hankel, full_matrices=False)
    if not singular[0] > 0:
        return dict(order=order, rank=0, poles=[], radius_hz=None, energy_hz=None)
    rank = max(2, min(order, int(np.sum(singular > 1e-6 * singular[0]))))
    sub = u[:, :rank]
    shift = np.linalg.lstsq(sub[:-1], sub[1:], rcond=1e-6)[0]
    poles = np.linalg.eigvals(shift.astype(complex))
    energy = _energies(frame, poles)
    records = []
    for pole, power in zip(poles, energy):
        hz = float(np.angle(pole) * FS / (2 * np.pi))
        radius = float(abs(pole))
        eligible = bool(0.5 <= radius <= 1.5 and 10 <= hz <= 120)
        records.append(
            dict(hz=hz, radius=radius, fitted_power=power, eligible=eligible),
        )
    candidates = [p for p in records if p["eligible"]]
    radial = max(candidates, key=lambda p: p["radius"], default=None)
    fitted = max(candidates, key=lambda p: p["fitted_power"], default=None)
    return dict(
        order=order,
        rank=rank,
        singular_ratios=(singular[: min(8, len(singular))] / singular[0]).tolist(),
        poles=records,
        radius_hz=radial["hz"] if radial else None,
        energy_hz=fitted["hz"] if fitted else None,
        eligible_count=len(candidates),
    )


def _registry(frame: np.ndarray) -> dict:
    scale = float(np.max(np.abs(frame)))
    if scale <= 1e-12:
        return dict(hz=None, rank=0, poles=[])
    frame = frame / scale
    if np.ptp(frame) <= 1e-12:
        return dict(hz=None, rank=0, poles=[])
    lag = 20
    snapshots = np.lib.stride_tricks.sliding_window_view(frame, 4 * lag + 1)[:, ::lag]
    coefficients, _, rank, _ = np.linalg.lstsq(
        snapshots[:, -2::-1],
        snapshots[:, -1],
        rcond=1e-2,
    )
    if rank < 2:
        return dict(hz=None, rank=int(rank), poles=[])
    poles = np.roots(np.r_[1.0, -coefficients])
    records = []
    best = None
    power = 0.05 * len(frame) * float(frame @ frame)
    phase = 2 * np.pi * np.arange(len(frame)) / FS
    for pole in poles:
        hz = float(np.angle(pole) * FS / (2 * np.pi * lag))
        projection = float(abs(np.exp(1j * hz * phase) @ frame) ** 2)
        records.append(dict(hz=hz, radius=float(abs(pole)), projection=projection))
        if 40 - 1e-9 <= hz <= 80 + 1e-9 and projection > power:
            power = projection
            best = float(np.clip(hz, 40, 80))
    return dict(hz=best, rank=int(rank), poles=records)


def diagnose_prony(voltage: np.ndarray, index: int) -> dict:
    """Reconstruct held estimates and isolate order and selector changes.

    Selector comparisons use the same poles and frame. Window comparisons
    intentionally keep the P03 solver fixed. Registry uses its own solver.
    """
    voltage = np.asarray(voltage, dtype=float)
    if voltage.ndim != 1 or not 519 <= index < len(voltage):
        raise ValueError("Expected a one-dimensional signal and index >= 519")
    if not np.isfinite(voltage[: index + 1]).all():
        raise ValueError("Signal must be finite through the requested index")
    p_end = index - ((index + 1) % 10)
    r_end = 511 + ((index - 511) // 32) * 32
    p_frame = _frame(voltage, p_end, P03_WINDOW)
    r_frame = _frame(voltage, r_end, REGISTRY_WINDOW)
    return dict(
        index=int(index),
        parameters=dict(
            p03_window=333,
            p03_hankel_shape=[166, 168],
            p03_order=4,
            p03_stride=10,
            registry_window=512,
            registry_order=4,
            registry_lag=20,
            registry_hop=32,
        ),
        p03_end=int(p_end),
        registry_end=int(r_end),
        p03=_p03(p_frame),
        registry=_registry(r_frame),
        p03_order2=_p03(p_frame, 2),
        p03_on_registry_window=_p03(r_frame),
        p03_at_registry_end=_p03(_frame(voltage, r_end, P03_WINDOW)),
        p03_long_at_own_end=_p03(_frame(voltage, p_end, REGISTRY_WINDOW)),
        registry_on_p03_window=_registry(p_frame),
    )
