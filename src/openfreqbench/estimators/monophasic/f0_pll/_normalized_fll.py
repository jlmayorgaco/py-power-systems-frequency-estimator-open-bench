"""Shared core of the opt-in ``normalized-v1`` policy of the SOGI-FLL methods.

The derivation and the measurements behind this policy are in
docs/next/FLL292.md. It differs from ``legacy-v1`` in two independent ways.

1.  Adaptation. ``d(omega)/dt = -gamma * k * omega * e * qv / (v'^2 + qv'^2)``.
    Averaged over a cycle near lock this gives ``d(omega)/dt = -gamma * (omega -
    omega_grid)``, so ``gamma`` is a rate in 1/s. The legacy loops omit the
    ``k * omega`` factor, which makes them ``k * omega`` times slower.
2.  Quadrature generator. The trapezoidal rule with ``tan(omega * Ts / 2)``
    prewarping has unit gain and exact quadrature at the centre frequency, so
    the tracking error vanishes at lock and the equilibrium is unbiased.
"""

from __future__ import annotations

import math
from typing import Any

LEGACY = "legacy-v1"
NORMALIZED = "normalized-v1"
_V2_MIN = 1e-6  # energy floor in pu^2


def adaptation_policy(config: dict[str, Any]) -> str:
    """Return the validated ``adaptation_policy``. The default is legacy-v1."""
    policy = config.get("adaptation_policy", LEGACY)
    if policy not in (LEGACY, NORMALIZED):
        raise ValueError(f"Unknown adaptation_policy: {policy!r}")
    return str(policy)


def normalized_step(
    state: tuple[float, float, float, float],
    sample: float,
    *,
    ts: float,
    k: float,
    gamma: float,
    omega_min: float,
    omega_max: float,
) -> tuple[float, float, float, float]:
    """Advance ``(v', qv', previous sample, omega)`` by one sample.

    ``ts`` is in seconds, ``gamma`` in 1/s and the frequencies in rad/s.
    """
    alpha, beta, previous, omega = state
    g = math.tan(0.5 * omega * ts)
    # Solve (I - g M) x_new = (I + g M) x + g k (previous + sample) [1, 0]
    # with M = [[-k, -1], [1, 0]].
    r_alpha = (1.0 - g * k) * alpha - g * beta + g * k * (previous + sample)
    r_beta = beta + g * alpha
    alpha_n = (r_alpha - g * r_beta) / (1.0 + g * k + g * g)
    beta_n = r_beta + g * alpha_n

    energy = max(alpha_n * alpha_n + beta_n * beta_n, _V2_MIN)
    slope = -gamma * k * omega * (sample - alpha_n) * beta_n / energy
    omega_n = min(max(omega + ts * slope, omega_min), omega_max)
    return alpha_n, beta_n, sample, omega_n
