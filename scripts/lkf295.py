"""LKF step response against the time between ``reset()`` and the event (#295).

Deterministic noiseless unit sine at 10 kHz, default configuration unless a row
says otherwise. The script only reads the estimator state. Run from the
repository root with ``python -m scripts.lkf295`` (a few minutes).
"""

from __future__ import annotations

import math

import numpy as np

from openfreqbench.estimators.registry import EstimatorRegistry

FS = 10_000.0
F1, F2 = 60.0, 59.5


def phase(t: np.ndarray, t0: float) -> np.ndarray:
    """Return the continuous input phase for a frequency step at ``t0``."""
    return 2 * np.pi * np.where(t < t0, F1 * t, F1 * t0 + F2 * (t - t0))


def run(t0: float, seconds: float, **config: float) -> tuple[np.ndarray, np.ndarray]:
    """Feed one trace sample by sample and return times and frequencies."""
    est = EstimatorRegistry.get("LKF")(config={"fs": FS, **config})
    t = np.arange(int(seconds * FS)) / FS
    v = np.sin(phase(t, t0))
    f = np.array([est.update(float(x), i / FS).frequency_hz for i, x in enumerate(v)])
    return t, f


def response(
    t: np.ndarray,
    f: np.ndarray,
    t0: float,
    fraction: float,
    end: float,
) -> float:
    """First time after ``t0`` at which ``fraction`` of ``F1 - end`` is covered."""
    after = t >= t0
    hit = np.flatnonzero((F1 - f[after]) / (F1 - end) >= fraction)
    return float(t[after][hit[0]] - t0) if hit.size else math.nan


def event_time_table() -> None:
    print("t0_s t63_s t95_s t63/t0 t95/t0 max|f-average|_Hz")
    for t0 in (0.5, 1.0, 2.0, 5.0, 10.0):
        t, f = run(t0, 22 * t0)
        t63, t95 = (response(t, f, t0, q, F2) for q in (0.632, 0.95))
        late = t >= t0 + 0.1
        average = F2 + (F1 - F2) * t0 / t[late]
        error = np.max(np.abs(f[late] - average))
        print(f"{t0} {t63:.4f} {t95:.4f} {t63 / t0:.3f} {t95 / t0:.3f} {error:.2e}")


def issue_record() -> None:
    t, f = run(1.0, 30.0)
    end = float(np.mean(f[-5000:]))
    t63, t95 = (response(t, f, 1.0, q, end) for q in (0.632, 0.95))
    print(f"30 s record, t0=1: final={end:.4f} t63={t63:.3f} t95={t95:.3f}")


def gains() -> None:
    """Peak gains over one cycle and covariance diagonal, step at 1 s."""
    est = EstimatorRegistry.get("LKF")(config={"fs": FS})
    t = np.arange(int(20 * FS)) / FS
    v = np.sin(phase(t, 1.0))
    starts = [int(s * FS) for s in (0.5, 1.0, 2.0, 5.0, 10.0, 19.9)]
    peak = np.zeros(4)
    print("t_s peak|K_ac| peak|K_as| peak|K_w| peak|t*K_w| P_ac P_as P_w")
    for i, x in enumerate(v):
        est.update(float(x), t[i])
        for start in starts:
            if 0 <= i - start < 167:
                # Private state is read for diagnosis. K = P_post H / r.
                a_c, a_s, omega = est._x
                c, s = math.cos(omega * t[i]), math.sin(omega * t[i])
                h = np.array([c, s, t[i] * (-a_c * s + a_s * c)])
                k = np.abs(est._P @ h / est._r)
                peak = np.maximum(peak, [k[0], k[1], k[2], k[2] * t[i]])
                if i - start == 166:
                    values = [*peak, *np.diag(est._P)]
                    print(f"{start / FS} " + " ".join(f"{u:.2e}" for u in values))
                    peak = np.zeros(4)


def phase_jump() -> None:
    """A 0.5 rad phase jump at 1 s appears as a frequency bias of 0.5/(2 pi t)."""
    est = EstimatorRegistry.get("LKF")(config={"fs": FS})
    t = np.arange(int(5 * FS)) / FS
    v = np.sin(2 * np.pi * F1 * t + np.where(t < 1.0, 0.0, 0.5))
    f = [est.update(float(x), t[i]).frequency_hz for i, x in enumerate(v)]
    for at in (1.1, 2.0, 4.999):
        i = round(at * FS)
        print(
            f"jump t={at}: f-60={f[i] - F1:.6f} predicted={0.5 / (2 * np.pi * at):.6f}",
        )


def configuration_sweep() -> None:
    print("q r t63_s t95_s f(30 s)")
    for q, r in (
        (1.0, 0.01),
        (1e-4, 0.01),
        (1e-2, 0.01),
        (100.0, 0.01),
        (1e4, 0.01),
        (1e6, 0.01),
        (1.0, 1e-4),
        (1.0, 1.0),
        (100.0, 1e-4),
        (1e-4, 1.0),
    ):
        t, f = run(1.0, 30.0, q=q, r=r)
        t63, t95 = (response(t, f, 1.0, a, F2) for a in (0.632, 0.95))
        print(f"{q:g} {r:g} {t63:.3f} {t95:.3f} {f[-1]:.4f}")


if __name__ == "__main__":
    event_time_table()
    issue_record()
    gains()
    phase_jump()
    configuration_sweep()
