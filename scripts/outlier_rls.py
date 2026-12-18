"""Diagnostic AR(2) probes. No changes to the two estimators under review."""

from __future__ import annotations

from math import acos, pi, sqrt

import numpy as np

from openfreqbench.application.control_audit import ATOL_HZ, EVENT, FS
from openfreqbench.estimators.registry import EstimatorRegistry

PROBE = 2106


def pole(theta, rate):
    """Real roots have no conjugate-pair angle. Never clamp them into a frequency."""
    a1, a2 = map(float, theta)
    if a1 * a1 + 4 * a2 >= 0:
        return dict(a1=a1, a2=a2, radius=None, angle_rad=None, hz=None)
    radius = sqrt(-a2)
    angle = acos(a1 / (2 * radius))
    return dict(
        a1=a1,
        a2=a2,
        radius=radius,
        angle_rad=angle,
        hz=angle * rate / (2 * pi),
    )


def historical(factory, voltage, expected):
    """Observe the real scalar state and recover the innovation before projection."""
    if not np.isfinite(expected).all():
        raise ValueError("Nonfinite RLS baseline")
    model = factory()
    if model.is_vff or model.dt != 1 / FS:
        raise ValueError("Expected fixed forgetting at 10 kHz")
    lam = model.lambda_fixed
    samples = {}
    raw = np.empty_like(voltage)
    projected = np.empty_like(voltage)
    cond = np.empty_like(voltage)
    den = np.empty_like(voltage)
    radius = np.empty_like(voltage)
    for i, z in enumerate(voltage):
        x = np.array([model.y_km1, model.y_km2])
        px = model.P @ x
        den[i] = lam + x @ px
        before = pole(model.theta + px / den[i] * (z - x @ model.theta), FS)
        f = model.step(float(z))
        if not np.isfinite(f) or abs(expected[i] - f) > ATOL_HZ:
            raise ValueError(f"RLS scalar mismatch at {i}")
        after = pole(model.theta, FS)
        raw[i] = np.nan if before["hz"] is None else before["hz"]
        projected[i] = after["hz"]
        cond[i] = np.linalg.cond(model.P)
        radius[i] = after["radius"]
        if i in (EVENT - 1, EVENT, EVENT + 1, PROBE):
            samples[str(i)] = dict(
                unprojected=before,
                projected=after,
                output_hz=f,
                gain_denominator=float(den[i]),
                condition_p=float(cond[i]),
            )
    post = slice(EVENT, None)
    return dict(
        lambda_fixed=lam,
        samples=samples,
        min_denominator=float(den.min()),
        max_condition_p=float(cond.max()),
        real_roots_post=int(np.isnan(raw[post]).sum()),
        radius_floor_post=int((radius[post] == model.pole_radius_min).sum()),
    ), dict(
        unprojected_hz=raw,
        projected_hz=projected,
        radius=radius,
        gain_denominator=den,
        condition_p=cond,
    )


def _registry_probe(voltage, expected):
    """Measure normalized updates. Preserve the actual output on every hold."""
    if not np.isfinite(expected).all():
        raise ValueError("Nonfinite RLS registry")
    model = EstimatorRegistry.build("RLS")
    rows = []
    for i, z in enumerate(voltage):
        update = model._decim_cnt + 1 == model._decim
        if update:
            x = np.asarray(list(model._y_sr)[-2:][::-1])
            scale = float(np.linalg.norm(x)) + 1e-12
            u = x / scale
            den = model._lam + float(u @ model._P @ u)
        output = model.update(float(z)).frequency_hz
        if not np.isfinite(output) or abs(expected[i] - output) > ATOL_HZ:
            raise ValueError(f"RLS registry mismatch at {i}")
        if update:
            a = float(model._theta[0]) / 2
            hz = acos(a) / (2 * pi * model._dt_eff) if abs(a) <= 1 else None
            rows.append(
                dict(
                    index=i,
                    normalization=scale,
                    gain_denominator=den,
                    condition_p=float(np.linalg.cond(model._P)),
                    pole=pole(model._theta, 1 / model._dt_eff),
                    unit_radius_hz=hz,
                    limited_hz=model._f_buf[-1],
                    output_hz=output,
                ),
            )
    return dict(
        lam=model._lam,
        decimation=model._decim,
        updates=rows,
        limited_count=sum(
            r["unit_radius_hz"] is None
            or abs(r["unit_radius_hz"] - r["limited_hz"]) > ATOL_HZ
            for r in rows
        ),
        last_update_at_probe=max(r["index"] for r in rows if r["index"] <= PROBE),
    )


def replay(voltage, *, full_history, complete_covariance):
    """Cross cold-start and covariance policies and expose extra warmup.

    Full history lets the prior age through two empty updates so the effective
    forgetting clock is unchanged. The observation has unit weight after
    normalization, hence the gain outer product in the Joseph identity.
    """
    config = EstimatorRegistry.get("RLS").default_config()
    decim, lam, width = config["decim"], config["lam"], config["win_smooth"]
    theta = np.array([2 * np.cos(2 * pi * 60 * decim / FS), -1.0])
    cov = np.eye(2) * 100
    y = np.r_[0.0, 0.0, voltage[decim - 1 :: decim]]
    coefficients, frequencies = [], []
    for j, z in enumerate(y[2:]):
        x = y[j : j + 2][::-1]
        scale = np.linalg.norm(x) + 1e-12
        u = x / scale if j >= 2 or not full_history else np.zeros(2)
        gain = cov @ u / (lam + u @ (cov @ u))
        theta += gain * (z / scale - theta @ u)
        transform = np.eye(2) - np.outer(gain, u)
        cov = transform @ cov @ transform.T / lam
        if complete_covariance:
            cov += np.outer(gain, gain)
        cov = (cov + cov.T) / 2
        coefficients.append(theta.copy())
        # Preserve and expose both existing output bounds in every arm.
        a1 = np.clip(theta[0], -1.9999, 1.9999)
        frequencies.append(acos(a1 / 2) / (2 * pi * decim / FS))
    skip = 2 if full_history else 0
    frequencies = frequencies[skip:]
    limited = np.clip(frequencies, 40, 80)
    moving = np.convolve(limited, np.ones(width) / width, mode="valid")
    hz = np.full(len(voltage), 60.0)
    start = decim * (width + skip) - 1
    if full_history:
        hz[:start] = np.nan
    hz[start:] = np.repeat(moving, decim)[: len(hz) - start]
    return hz, np.array(coefficients), int(np.sum(limited != frequencies))


def diagnose_rls(factory, t, voltage, p03_hz, registry_hz):
    p03, state = historical(factory, voltage, p03_hz)
    local = _registry_probe(voltage, registry_hz)
    variants = {}
    for name, params in (
        ("lambda_one", {"lambda_fixed": 1.0}),
        ("radius_min_001", {"pole_radius_min": 0.01}),
    ):
        variants["p03_" + name] = factory(**params).estimate(t.copy(), voltage.copy())
        # Fork the same learned state after the first event observation.
        probe = factory()
        cut = EVENT + 1
        prefix = probe.step_vectorized(voltage[:cut].copy())
        np.testing.assert_allclose(prefix, p03_hz[:cut], rtol=0, atol=ATOL_HZ)
        for key, value in params.items():
            setattr(probe, key, value)
        variants["p03_" + name + "_from_2001"] = np.r_[
            prefix,
            probe.step_vectorized(voltage[cut:].copy()),
        ]
    limits = {}
    for history in (False, True):
        for cov in (False, True):
            hz, theta, n = replay(
                voltage,
                full_history=history,
                complete_covariance=cov,
            )
            if not history and not cov:
                measured = [
                    [u["pole"]["a1"], u["pole"]["a2"]] for u in local["updates"]
                ]
                np.testing.assert_allclose(theta, measured, rtol=0, atol=1e-10)
                np.testing.assert_allclose(hz, registry_hz, rtol=0, atol=ATOL_HZ)
            else:
                arm = (
                    "registry_"
                    + ("history" if history else "padded")
                    + ("_joseph" if cov else "_original_cov")
                )
                variants[arm] = hz
                limits[arm] = n
    return dict(p03=p03, registry=local, variant_limited_counts=limits), state, variants
