"""Diagnosis of the SOGI-FLL adaptation and the SRF-PLL ripple. Issue #292.

``diagnosis`` prints the tables of docs/next/FLL292.md, ``holdout`` the
comparison on inputs that the diagnosis does not use and ``stress`` the worst
errors flagged as valid during startup, abrupt events and loss of signal.
"""

from __future__ import annotations

import argparse
import math

import numpy as np

from openfreqbench.estimators.registry import EstimatorRegistry

FS = 10_000.0
K = 1.414
GAMMA = 50.0
TWO_PI = 2 * math.pi
QSG = {"SOGI_FLL": "heun", "DSOGI_FLL": "euler"}
HOLDOUT_SEEDS = tuple(range(29201, 29213))
NORMALIZED = {"adaptation_policy": "normalized-v1"}
METHODS = {
    "SOGI_FLL legacy": ("SOGI_FLL", {}),
    "SOGI_FLL norm": ("SOGI_FLL", NORMALIZED),
    "DSOGI_FLL legacy": ("DSOGI_FLL", {}),
    "DSOGI_FLL norm": ("DSOGI_FLL", NORMALIZED),
    "SOGI_PLL": ("SOGI_PLL", {}),
}


def sine(hz, fs=FS, phase=0.0):
    """Unit sine whose instantaneous frequency at each sample is ``hz``."""
    return np.sin(TWO_PI * np.cumsum(hz) / fs + phase)


def run(name, voltage, *, start_hz=None, fs=FS, **config):
    """Feed samples to a registered method, optionally from another omega."""
    est = EstimatorRegistry.get(name)(config={"fs": fs, **config})
    if start_hz is not None:
        est._omega = TWO_PI * start_hz  # initial condition of the experiment
    return np.array(
        [est.update(float(v), i / fs).frequency_hz for i, v in enumerate(voltage)],
    )


def qsg(kind, w, ts, k=K):
    """Return A, b0, b1 of x[n] = A x[n-1] + b0 v[n] + b1 v[n-1]."""
    m = np.array([[-k, -1.0], [1.0, 0.0]])
    u = np.array([k, 0.0])
    eye = np.eye(2)
    if kind == "trapezoidal":  # prewarped, as in normalized-v1
        g = math.tan(w * ts / 2)
        inv = np.linalg.inv(eye - g * m)
        return inv @ (eye + g * m), g * inv @ u, g * inv @ u
    h = w * ts
    if kind == "euler":
        return eye + h * m, h * u, 0 * u
    a = eye + h * m + h * h / 2 * m @ m
    b = h * u + h * h / 2 * m @ u
    if kind == "heun-mean":  # same step, input averaged over the interval
        return a, b / 2, b / 2
    return a, b, 0 * u


def drift(kind, f, w, *, fs=FS, instantaneous=False, prior_error=False):
    """Average e*qv/V^2 for a tone ``f`` with the centre frequency frozen at w."""
    z = np.exp(1j * TWO_PI * f / fs)
    a, b0, b1 = qsg(kind, w, 1 / fs)
    x = np.linalg.solve(np.eye(2) - a / z, b0 + b1 / z)
    e = 1 - x[0] * (1 / z if prior_error else 1)
    if not instantaneous:
        return float((e * x[1].conj()).real / (abs(x[0]) ** 2 + abs(x[1]) ** 2))
    turn = np.exp(1j * np.arange(720) * TWO_PI / 720)
    alpha, beta = (x[0] * turn).real, (x[1] * turn).real
    return float(np.mean((e * turn).real * beta / (alpha**2 + beta**2)))


def predict(name, f, *, fs=FS, gamma=GAMMA):
    """Equilibrium in Hz and time constant in s from the discrete equations."""
    options = {
        "fs": fs,
        "instantaneous": name == "DSOGI_FLL",
        "prior_error": name == "DSOGI_FLL",
    }

    def rate(w):
        return drift(QSG[name], f, w, **options)

    low, high = TWO_PI * f * 0.9, TWO_PI * f * 1.1
    for _ in range(60):
        mid = (low + high) / 2
        low, high = (low, mid) if rate(mid) > 0 else (mid, high)
    slope = (rate(low + 0.01) - rate(low - 0.01)) / 0.02
    return low / TWO_PI, 1 / (gamma * slope)


def time_constant(trace, fs=FS, span_s=0.2):
    """Fit one exponential from three equally spaced window means."""
    n = int(span_s * fs)
    middle = (len(trace) - n) // 2
    first, second, third = (
        trace[i : i + n].mean() for i in (0, middle, len(trace) - n)
    )
    return -middle / fs / math.log((third - second) / (second - first))


def reach(trace, start, target, fraction=0.632, fs=FS):
    """Time in s to cover ``fraction`` of the way from start to target."""
    moved = (trace - start) / (target - start)
    hits = np.flatnonzero(moved >= fraction)
    return hits[0] / fs if hits.size else math.nan


def fll(voltage, *, kind="heun", average=True, divide=True, factor=False, gain, start):
    """SOGI_FLL equations with each ingredient selectable. Output unsmoothed."""
    ts = 1 / FS
    w = TWO_PI * start
    x = np.zeros(2)
    before = 0.0
    energies = [0.5]
    out = np.empty(len(voltage))
    for i, v in enumerate(voltage):
        a, b0, b1 = qsg(kind, w, ts)
        x = a @ x + b0 * v + b1 * before
        before = v
        energies.append(float(x @ x))
        energy = np.mean(energies[-83:]) if average else energies[-1]
        scale = max(float(energy), 1e-4) if divide else 1.0
        w -= ts * gain * (K * w if factor else 1) * (v - x[0]) * x[1] / scale
        w = min(max(w, TWO_PI * 40), TWO_PI * 80)
        out[i] = w / TWO_PI
    return out


def srf(voltage, *, kind="euler", kp=125.0, ki=3906.25, ema=1.0, frozen=False):
    """SRF_PLL equations with selectable QSG, gains and output filter."""
    ts = 1 / FS
    nominal = TWO_PI * 60
    w, theta, integral, filtered = nominal, 0.0, 0.0, 60.0
    x = np.zeros(2)
    before = 0.0
    out = np.empty(len(voltage))
    for i, v in enumerate(voltage):
        a, b0, b1 = qsg(kind, nominal if frozen else w, ts)
        x = a @ x + b0 * v + b1 * before
        before = v
        vq = -x[0] * math.sin(theta) + x[1] * math.cos(theta)
        integral = min(max(integral + ki * ts * vq, -TWO_PI * 20), TWO_PI * 20)
        w = min(max(nominal + kp * vq + integral, TWO_PI * 40), TWO_PI * 80)
        theta = (theta + ts * w) % TWO_PI
        filtered += ema * (w / TWO_PI - filtered)
        out[i] = filtered
    return out


def diagnosis():
    print("== Legacy loops, gamma 50: predicted and measured")
    print("method f_hz k*w/gamma_s tau_model_s tau_fit_s eq_model_hz eq_gamma1000_hz")
    for name in QSG:
        for f in (50.0, 60.0):
            eq, tau = predict(name, f)
            tone = sine(np.full(int(8 * FS), f))
            fit = time_constant(run(name, tone, start_hz=eq + 0.5)[int(FS) :])
            fast = run(name, tone, start_hz=f, gamma=1000.0)[-int(FS) :].mean()
            print(
                f"{name:9s} {f:.0f} {K * TWO_PI * f / GAMMA:7.3f} {tau:7.3f} "
                f"{fit:7.3f} {eq:8.4f} {fast:8.4f}",
            )

    print("== Step 60 to 59.5 Hz at 1 s, defaults, 30 s record")
    hz = np.where(np.arange(int(30 * FS)) < FS, 60.0, 59.5)
    for name in QSG:
        trace = run(name, sine(hz))
        before, last = trace[int(0.8 * FS) : int(FS)].mean(), trace[-5000:].mean()
        after = trace[int(FS) :]
        print(
            f"{name:9s} before={before:.4f} last_0.5s={last:.4f} "
            f"t63_to_last={reach(after, before, last):.3f} "
            f"tau_fit={time_constant(after[int(FS) :]):.3f} "
            f"tau_model={predict(name, 59.5)[1]:.3f} "
            f"eq_model={predict(name, 59.5)[0]:.4f}",
        )

    print("== normalized-v1, gamma 50")
    for name in QSG:
        for f in (50.0, 60.0):
            trace = run(
                name,
                sine(np.full(int(2 * FS), f)),
                adaptation_policy="normalized-v1",
            )[-int(FS) :]
            print(
                f"{name:9s} {f:.0f} mean_error={trace.mean() - f:+.2e} "
                f"p2p={np.ptp(trace):.2e}",
            )
        hz = np.where(np.arange(int(2 * FS)) < FS, 60.0, 59.5)
        trace = run(name, sine(hz), adaptation_policy="normalized-v1")[int(FS) :]
        print(
            f"{name:9s} step t63={reach(trace, 60, 59.5):.4f} "
            f"t95={reach(trace, 60, 59.5, 0.95):.4f}",
        )

    print("== SOGI_FLL offset on a 60 Hz tone, one change at a time")
    tone = sine(np.full(int(5 * FS), 60.0))
    fast = 1000.0
    cases = {
        "legacy equations": {"gain": fast},
        "instantaneous energy": {"gain": fast, "average": False},
        "no energy division": {"gain": fast, "divide": False},
        "k*w factor": {"gain": fast / (K * TWO_PI * 60), "factor": True},
        "Heun, mean input": {"gain": fast, "kind": "heun-mean"},
        "Euler": {"gain": fast, "kind": "euler"},
        "trapezoidal": {"gain": fast, "kind": "trapezoidal"},
    }
    for label, options in cases.items():
        trace = fll(tone, start=60.0, **options)[-int(FS) :]
        print(f"{label:22s} error={trace.mean() - 60:+.5f} p2p={np.ptp(trace):.5f}")
    for fs in (5_000.0, 10_000.0, 20_000.0, 50_000.0):
        eq, _ = predict("SOGI_FLL", 60.0, fs=fs)
        approx = -K * TWO_PI * 60**2 / (4 * fs)
        print(f"fs={fs:.0f} model={eq - 60:+.5f} -k*pi*f^2*Ts/2={approx:+.5f}")

    print("== SRF_PLL ripple on a 60 Hz tone, one change at a time")
    tone = sine(np.full(int(2 * FS), 60.0))
    gap = np.abs(srf(tone) - run("SRF_PLL", tone)).max()
    print(f"max difference between this loop and SRF_PLL: {gap:.1e} Hz")
    cases = {
        "legacy equations": {},
        "QSG at fixed 60 Hz": {"frozen": True},
        "QSG Heun": {"kind": "heun"},
        "QSG Heun, mean input": {"kind": "heun-mean"},
        "QSG trapezoidal": {"kind": "trapezoidal"},
        "kp/2, ki/4": {"kp": 62.5, "ki": 3906.25 / 4},
        "kp/2": {"kp": 62.5},
        "ki=0": {"ki": 0.0},
        "output EMA 0.015": {"ema": 0.015},
    }
    for label, options in cases.items():
        trace = srf(tone, **options)[-int(FS) :]
        print(
            f"{label:22s} p2p={np.ptp(trace):.5f} rms={trace.std():.5f} "
            f"mean_error={trace.mean() - 60:+.5f}",
        )
    print(f"kp*w*Ts/(4*pi) = {125 * 60 / FS / 2:.4f} Hz")


def holdout_input(case, seed):
    """Return voltage, reference and the event time in s, if any."""
    rng = np.random.default_rng(seed)
    n = int(2 * FS)
    t = np.arange(n) / FS
    phase, amplitude = rng.uniform(0, TWO_PI), rng.uniform(0.5, 1.5)
    hz = {
        "tone 61.3": np.full(n, 61.3),
        "step +0.8": np.where(t < 1, 60.0, 60.8),
        "step -1.4": np.where(t < 1, 60.0, 58.6),
        "ramp +2 Hz/s": 60 + 2 * np.maximum(t - 1, 0),
    }.get(case, np.full(n, 60.0))
    voltage = sine(hz, phase=phase)
    turn = TWO_PI * np.cumsum(hz) / FS + phase
    if case == "h3 5%, h5 3%":
        voltage += 0.05 * np.sin(3 * turn) + 0.03 * np.sin(5 * turn)
    elif case == "noise 40 dB":
        voltage += rng.normal(0, math.sqrt(0.5) / 100, n)
    elif case == "dc 10%":
        voltage += 0.1
    elif case == "dropout 0.2 s":
        voltage[(t >= 0.8) & (t < 1.0)] = 0.0
    return amplitude * voltage, hz


def holdout():
    cases = (
        "tone 61.3",
        "step +0.8",
        "step -1.4",
        "ramp +2 Hz/s",
        "h3 5%, h5 3%",
        "noise 40 dB",
        "dc 10%",
        "dropout 0.2 s",
    )
    print(f"RMSE in Hz over 1-2 s, mean (max) of {len(HOLDOUT_SEEDS)} seeds")
    print("case | " + " | ".join(METHODS))
    for case in cases:
        cells = []
        inside = []
        for name, config in METHODS.values():
            scores = []
            event = []
            for seed in HOLDOUT_SEEDS:
                voltage, hz = holdout_input(case, seed)
                error = run(name, voltage, **config) - hz
                scores.append(math.sqrt(np.mean(error[int(FS) :] ** 2)))
                event.append(math.sqrt(np.mean(error[int(0.8 * FS) : int(FS)] ** 2)))
            cells.append(f"{np.mean(scores):.4f} ({max(scores):.4f})")
            inside.append(f"{np.mean(event):.4f} ({max(event):.4f})")
        if case == "dropout 0.2 s":
            print("inside the dropout, 0.8-1.0 s | " + " | ".join(inside))
            case = "recovery after the dropout"
        print(f"{case} | " + " | ".join(cells), flush=True)


def stress_input(case, phase):
    """Return one second of voltage and the first sample to score."""
    n = int(FS)
    event = n // 2
    after = np.arange(n) >= event
    turn = TWO_PI * 60 * np.arange(n) / FS + phase
    if case == "noise only":
        return np.random.default_rng(29292).normal(0, 0.01, n), 0
    if case == "phase jump 90 deg":
        return np.sin(turn + np.where(after, math.pi / 2, 0)), event
    if case == "phase jump 30 deg":
        return np.sin(turn + np.where(after, math.pi / 6, 0)), event
    if case == "sag to 0.1 pu":
        return np.sin(turn) * np.where(after, 0.1, 1.0), event
    if case == "dropout 0.2 s":
        lost = after & (np.arange(n) < event + 2000)
        return np.where(lost, 0.0, np.sin(turn)), event
    return np.sin(turn), 0


def stress():
    cases = (
        "cold start",
        "phase jump 90 deg",
        "phase jump 30 deg",
        "sag to 0.1 pu",
        "dropout 0.2 s",
        "noise only",
    )
    print("Worst |error| from 60 Hz over valid samples, unit sine, 24 phases")
    print("(noise only: one trace). In brackets, ms from start or event until")
    print("the error stays within 0.1 Hz, worst phase, over a 1 s record.")
    print("case | " + " | ".join(METHODS))
    invalid = 0
    for case in cases:
        phases = [0.0] if case == "noise only" else np.arange(24) * TWO_PI / 24
        cells = []
        for name, config in METHODS.values():
            worst, settled = 0.0, 0.0
            for phase in phases:
                voltage, first = stress_input(case, phase)
                est = EstimatorRegistry.get(name)(config={"fs": FS, **config})
                out = [est.update(float(v), i / FS) for i, v in enumerate(voltage)]
                valid = np.array([o.valid for o in out])[first:]
                error = np.abs([o.frequency_hz - 60 for o in out])[first:]
                worst = max(worst, error[valid].max())
                late = np.flatnonzero(error > 0.1)
                last = late[-1] + 1 if late.size else 0
                settled = max(settled, math.inf if last == len(error) else last)
                if first:
                    invalid += int((~valid).sum())
            cells.append(f"{worst:.3f} [{settled / FS * 1000:.1f}]")
        print(f"{case} | " + " | ".join(cells), flush=True)
    print(f"samples flagged invalid after an event, all methods: {invalid}")

    print("== normalized-v1, unit sine plus 0.1 pu DC, RMSE in Hz over 1-2 s")
    for f in (57.0, 60.0, 62.0):
        voltage = sine(np.full(int(2 * FS), f)) + 0.1
        for name in QSG:
            error = run(name, voltage, **NORMALIZED)[int(FS) :] - f
            print(f"{name:9s} {f:.0f} {math.sqrt(np.mean(error**2)):.4f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=("diagnosis", "holdout", "stress"))
    parts = {"diagnosis": diagnosis, "holdout": holdout, "stress": stress}
    parts[parser.parse_args().part]()
