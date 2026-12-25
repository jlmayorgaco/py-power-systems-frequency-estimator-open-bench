"""Second implementation of the two-state unscented filter, in decimal arithmetic.

Written from the published equations to check the losses recorded in #212. It
imports nothing from the package or from the other study scripts. It is slow and
is not an estimator.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal, localcontext
from typing import NamedTuple

DIGITS = 50
PI = Decimal(
    "3.14159265358979323846264338327950288419716939937510582097494459230781640629",
)
ZERO, ONE, TWO = Decimal(0), Decimal(1), Decimal(2)


class Trace(NamedTuple):
    """Internal frequency per sample and the worst value of every invariant."""

    hz: list[float]
    weight_sum_error: float
    mean_error: float
    covariance_error: float
    min_innovation_variance: float
    min_determinant: float
    min_variance: float
    max_normalized_innovation: float


def sine(angle: Decimal) -> Decimal:
    """Taylor series after reduction to [-pi, pi]."""
    angle = angle % (2 * PI)
    if angle > PI:
        angle -= 2 * PI
    elif angle < -PI:
        angle += 2 * PI
    term = total = angle
    square = angle * angle
    k = 1
    while abs(term) > Decimal(10) ** -(DIGITS + 2):
        term = -term * square / ((k + 1) * (k + 2))
        total += term
        k += 2
    return total


def previous_cycle_peak(voltage: Sequence[float], length: int) -> list[Decimal]:
    """Peak from the RMS of the preceding cycle. 1 pu until one cycle has passed."""
    with localcontext() as context:
        context.prec = DIGITS
        squares = [Decimal(float(v)) ** 2 for v in voltage]
        out = [ONE] * len(squares)
        energy = sum(squares[:length], ZERO)
        for n in range(length, len(squares)):
            out[n] = max(Decimal("0.001"), (2 * energy / length).sqrt())
            energy += squares[n] - squares[n - length]
        return out


def run(
    voltage: Sequence[float],
    amplitude: Sequence[Decimal],
    *,
    q: float,
    r: float,
    start_hz: float = 60.0,
    start_phase: float = 0.0,
    fs: int = 10_000,
    alpha: float = 1e-3,
    beta: float = 2.0,
    kappa: float = 0.0,
) -> Trace:
    """Filter a record and evaluate the invariants at every sample."""
    with localcontext() as context:
        context.prec = DIGITS
        period = ONE / fs
        noise, variance = Decimal(q) ** 2, Decimal(r)
        a2 = Decimal(alpha) ** 2
        spread = a2 * (TWO + Decimal(kappa))
        side = ONE / (2 * spread)
        mean_w = [(spread - 2) / spread, side, side, side, side]
        cov_w = [mean_w[0] + ONE - a2 + Decimal(beta), side, side, side, side]
        phase, omega = Decimal(start_phase), 2 * PI * Decimal(start_hz)
        p00, p01, p11 = Decimal(10), ZERO, Decimal(10)
        low, high = 2 * PI * 20, 2 * PI * 160
        hz: list[float] = []
        mean_error = cov_error = worst_nis = ZERO
        min_s = min_det = min_var = Decimal("Infinity")
        for sample, peak in zip(voltage, amplitude, strict=True):
            # Lower Cholesky factor of spread * P, one offset per column.
            l00 = (spread * p00).sqrt()
            l10 = spread * p01 / l00
            l11 = (spread * p11 - l10 * l10).sqrt()
            columns = ((l00, l10), (ZERO, l11))
            points = [(phase, omega)]
            points += [(phase + a, omega + b) for a, b in columns]
            points += [(phase - a, omega - b) for a, b in columns]
            m0 = sum((w * p[0] for w, p in zip(mean_w, points, strict=True)), ZERO)
            m1 = sum((w * p[1] for w, p in zip(mean_w, points, strict=True)), ZERO)
            mean_error = max(mean_error, abs(m0 - phase), abs(m1 - omega))
            for i, j, expected in ((0, 0, p00), (0, 1, p01), (1, 1, p11)):
                centre = (phase, omega)
                moment = sum(
                    (
                        side * (p[i] - centre[i]) * (p[j] - centre[j])
                        for p in points[1:]
                    ),
                    ZERO,
                )
                cov_error = max(cov_error, abs(moment - expected))

            moved = [(a + period * b, b) for a, b in points]
            m0 = sum((w * p[0] for w, p in zip(mean_w, moved, strict=True)), ZERO)
            m1 = sum((w * p[1] for w, p in zip(mean_w, moved, strict=True)), ZERO)
            measured = [peak * sine(p[0]) for p in moved]
            z = sum((w * y for w, y in zip(mean_w, measured, strict=True)), ZERO)
            c00 = c01 = c11 = s = x0 = x1 = ZERO
            for w, (a, b), y in zip(cov_w, moved, measured, strict=True):
                da, db, dy = a - m0, b - m1, y - z
                c00 += w * da * da
                c01 += w * da * db
                c11 += w * db * db
                s += w * dy * dy
                x0 += w * da * dy
                x1 += w * db * dy
            c11 += noise
            s += variance
            innovation = Decimal(float(sample)) - z
            k0, k1 = x0 / s, x1 / s
            phase, omega = m0 + k0 * innovation, m1 + k1 * innovation
            p00, p01, p11 = c00 - k0 * k0 * s, c01 - k0 * k1 * s, c11 - k1 * k1 * s
            min_s = min(min_s, s)
            min_var = min(min_var, p00, p11)
            min_det = min(min_det, p00 * p11 - p01 * p01)
            worst_nis = max(worst_nis, innovation * innovation / s)
            phase %= 2 * PI
            omega = max(low, min(high, omega))
            hz.append(float(omega / (2 * PI)))
        return Trace(
            hz=hz,
            weight_sum_error=float(abs(sum(mean_w, ZERO) - 1)),
            mean_error=float(mean_error),
            covariance_error=float(cov_error),
            min_innovation_variance=float(min_s),
            min_determinant=float(min_det),
            min_variance=float(min_var),
            max_normalized_innovation=float(worst_nis),
        )
