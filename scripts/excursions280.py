"""Reproduce and attribute the two frozen excursions of 209-v1 (#280).

F16 block 59 holds the largest RLS error of the panel and F35 block 30 the
largest ZCD error. The inputs are regenerated from the frozen generator and
must match the SHA-256 stored with the original traces. A mismatch stops the
study.

The diagnostics below do not call an estimator. ``rls`` is a covariance
recursion with switches for one intervention at a time, ``rls_exact`` solves
the same problem in information form with 50 decimal digits, and ``zcd`` works
on the whole vector of sign changes. ``--p03`` and ``--campaign`` compare them
with the pinned source and with the stored traces.

No value is clipped or removed. The 0 to 120 Hz flag only locates runs.
"""

from __future__ import annotations

import argparse
import csv
from decimal import Decimal, localcontext
from fractions import Fraction
import io
from itertools import pairwise
import math
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from openfreqbench.application import panel_signals as frozen
from openfreqbench.application.panel_protocol import MODULES
from openfreqbench.estimators.monophasic.f3_recursive.rls import RLSEstimator
from openfreqbench.estimators.monophasic.f3_recursive.zero_crossing import (
    ZeroCrossingEstimator,
)

Floats = NDArray[np.float64]
Row = dict[str, Any]
ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/next/evidencia/tail280"
FS, EVENT, N = frozen.FS, frozen.EVENT, 8001
LOW_HZ, HIGH_HZ = 0.0, 120.0  # Exploratory flag of #280, never a filter.
# input_sha256 of the original 209-v1 traces, run on 2026-12-17.
INPUTS = {
    ("F16", 59): "4ba862bdc5f4ab13db2ad4eb76decf2b8337e557fcaab7a3f46360840f1fb763",
    ("F35", 30): "88230b713be76f276b1ef0ea7656ba1c0ca9d99a1a0602f15d292da7dac67cf4",
}
CORRECTED_RLS = {"startup_policy": "measured-v1", "covariance_policy": "joseph-v1"}
CORRECTED_ZCD = {"validity_policy": "measured-v1"}


def record(case: str, block: int, *, strict: bool = True) -> tuple[Floats, ...]:
    """Return time, voltage and reference, or stop on a different input."""
    t, v, ref, _ = frozen.generate(case, block)
    if strict and frozen.array_hash(v) != INPUTS[case, block]:
        raise ValueError(f"{case} block {block} does not match the recorded input")
    return t, v, ref


def split(case: str, block: int) -> tuple[Floats, Floats]:
    """Return the noise-free waveform and the noise of a frozen record."""
    spec = frozen.CONDITIONS[case]
    draws = frozen._draws(frozen.SEED, block, spec.noise)[1]
    noise = 10.0 ** (-spec.db / 20) / np.sqrt(2) * draws
    return frozen.generate(case, block)[1] - noise, noise


def outside(hz: Floats) -> NDArray[np.bool_]:
    """Diagnostic flag. A missing value is not flagged, it is counted apart."""
    return np.asarray((hz < LOW_HZ) | (hz > HIGH_HZ))


def runs(mask: NDArray[np.bool_]) -> list[tuple[int, int]]:
    """Return the half-open bounds of each run of true values."""
    edges = np.flatnonzero(np.diff(np.r_[False, mask, False].astype(int)))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist(), strict=True))


# ── RLS of P03: AR(2) at 10 kHz, projected poles, 3 % output smoothing ────────


def rls(
    v: Floats,
    *,
    lam: float = 0.995,
    radius_min: float = 0.95,
    lags: tuple[float, float] = (0.0, 0.0),
    reset_covariance: int | None = None,
) -> dict[str, Floats]:
    """Return raw, projected and delivered frequency with the filter state.

    ``raw`` is the pole angle before projection, NaN when the poles are real.
    ``reset_covariance`` restores the initial covariance before that sample.
    """
    a1, a2 = 2 * math.cos(2 * math.pi * 60 / FS), -1.0
    p11 = p22 = 0.01
    p12 = 0.0
    y1, y2 = lags
    delivered = 60.0
    out = {
        k: np.full(len(v), np.nan)
        for k in ("raw", "radius", "projected", "delivered", "denominator", "condition")
    }
    for i, z in enumerate(v.tolist()):
        if i == reset_covariance:
            p11 = p22 = 0.01
            p12 = 0.0
        g1, g2 = p11 * y1 + p12 * y2, p12 * y1 + p22 * y2
        den = lam + y1 * g1 + y2 * g2
        error = z - a1 * y1 - a2 * y2
        a1 += g1 / den * error
        a2 += g2 / den * error
        disc = a1 * a1 + 4 * a2
        if disc < 0:
            out["raw"][i] = math.acos(a1 / (2 * math.sqrt(-a2))) * FS / (2 * math.pi)
            out["radius"][i] = math.sqrt(-a2)
        else:  # Two real poles have no oscillation frequency.
            out["radius"][i] = max(
                abs(a1 + math.sqrt(disc)) / 2,
                abs(a1 - math.sqrt(disc)) / 2,
            )
        r = min(1.0, max(radius_min, math.sqrt(max(-a2, 1e-12))))
        limit = 2 * r * 0.999999
        a1, a2 = min(limit, max(-limit, a1)), -r * r
        p11 = (p11 - g1 * g1 / den) / lam
        p12 = (p12 - g1 * g2 / den) / lam
        p22 = (p22 - g2 * g2 / den) / lam
        projected = math.acos(a1 / (2 * r)) * FS / (2 * math.pi)
        delivered = 0.97 * delivered + 0.03 * projected
        out["projected"][i], out["delivered"][i] = projected, delivered
        out["denominator"][i] = den
        root = math.hypot(p11 - p22, 2 * p12)
        out["condition"][i] = (p11 + p22 + root) / (p11 + p22 - root)
        y1, y2 = z, y1
    return out


def rls_exact(v: Floats, digits: int = 50) -> Floats:
    """Solve the same recursion in information form with decimal arithmetic."""
    with localcontext() as context:
        context.prec = digits
        lam, floor = Decimal("0.995"), Decimal("0.95")
        a1, a2 = Decimal(2 * math.cos(2 * math.pi * 60 / FS)), Decimal(-1)
        s11 = s22 = 1 / Decimal("0.01")
        s12 = y1 = y2 = Decimal(0)
        delivered = 60.0
        out = np.empty(len(v))
        for i, z in enumerate(map(Decimal, v.tolist())):
            s11 = lam * s11 + y1 * y1
            s12 = lam * s12 + y1 * y2
            s22 = lam * s22 + y2 * y2
            det = s11 * s22 - s12 * s12
            error = z - a1 * y1 - a2 * y2
            a1 += (s22 * y1 - s12 * y2) / det * error
            a2 += (s11 * y2 - s12 * y1) / det * error
            r = min(Decimal(1), max(floor, max(-a2, Decimal("1e-12")).sqrt()))
            limit = 2 * r * Decimal("0.999999")
            a1, a2 = min(limit, max(-limit, a1)), -r * r
            projected = math.acos(float(a1 / (2 * r))) * FS / (2 * math.pi)
            delivered = 0.97 * delivered + 0.03 * projected
            out[i] = delivered
            y1, y2 = z, y1
    return out


def batch_poles(v: Floats) -> tuple[float, float, bool]:
    """Fit AR(2) by unweighted least squares, without recursion or projection."""
    x = np.c_[v[1:-1], v[:-2]]
    a1, a2 = np.linalg.lstsq(x, v[2:], rcond=None)[0]
    return float(a1), float(a2), bool(a1 * a1 + 4 * a2 < 0)


# ── ZCD of P03: rising sign changes, linear interpolation, hold ──────────────


def zcd(
    v: Floats,
    *,
    arm_pu: float = 0.0,
    fraction: float | None = None,
) -> tuple[Floats, Floats, NDArray[np.int64]]:
    """Return the held output, the crossing times and their delivery samples.

    ``arm_pu`` requires a previous value at or below ``-arm_pu`` since the last
    crossing. ``fraction`` replaces the interpolation with a constant.
    """
    rising = np.flatnonzero((v[:-1] <= 0) & (v[1:] > 0))
    if arm_pu:
        kept, start = [], 0
        for i in rising.tolist():
            if v[start : i + 1].min() <= -arm_pu:
                kept.append(i)
                start = i + 1
        rising = np.asarray(kept, dtype=np.int64)
    part = v[rising] / (v[rising] - v[rising + 1]) if fraction is None else fraction
    cross = rising + part
    out = np.full(len(v), 60.0)
    for start, hz in zip(rising[1:] + 1, FS / np.diff(cross), strict=True):
        out[start:] = hz
    return out, cross, rising + 1


def zcd_exact(v: Floats, first: int, second: int) -> float:
    """Frequency between two delivery samples with rational arithmetic."""

    def root(k: int) -> Fraction:
        a, b = Fraction(float(v[k - 1])), Fraction(float(v[k]))
        return k - 1 + a / (a - b)

    return float(FS / (root(second) - root(first)))


def true_roots(clean: Floats) -> list[tuple[float, str]]:
    """Return the sign changes of the noise-free waveform with their direction."""
    sign = clean > 0
    index = np.flatnonzero(sign[1:] != sign[:-1])
    return [
        (
            float(i + clean[i] / (clean[i] - clean[i + 1])),
            "rising" if clean[i + 1] > 0 else "falling",
        )
        for i in index.tolist()
    ]


# ── Attribution ──────────────────────────────────────────────────────────────


def _probe(case: str, block: int, method: str, name: str, hz: Floats, at: int) -> Row:
    """Describe one intervention. ``at`` is the first sample of ``hz``."""
    ref = record(case, block)[2]
    full = np.full(N, np.nan)
    full[at:] = hz
    error = np.abs(full - ref)
    flagged = outside(full)
    return dict(
        case=case,
        block=block,
        method=method,
        intervention=name,
        first_sample=at,
        pre_peak_error_hz=float(np.nanmax(error[max(1000, at) : EVENT])),
        post_peak_error_hz=float(np.nanmax(error[EVENT + 1 :])),
        pre_flagged_samples=int(flagged[max(1000, at) : EVENT].sum()),
        post_flagged_samples=int(flagged[EVENT + 1 :].sum()),
        startup_flagged_samples=int(flagged[: max(1000, at)].sum()),
    )


def interventions() -> list[Row]:
    rows: list[Row] = []
    for case, block in INPUTS:
        _, v, _ = record(case, block)
        clean, noise = split(case, block)
        tone = split("F32", block)[0]  # Same phase, no event.
        inputs = {
            "baseline": v,
            "event without noise": clean,
            "noise without event": tone + noise,
            "neither": tone,
            "noise only before the event": np.r_[v[:EVENT], clean[EVENT:]],
            "noise only from the event": np.r_[clean[:EVENT], v[EVENT:]],
        }
        for name, x in inputs.items():
            rows.append(_probe(case, block, "rls", name, rls(x)["delivered"], 0))
            rows.append(_probe(case, block, "zcd", name, zcd(x)[0], 0))
        rows.append(
            _probe(case, block, "rls", "50-digit information form", rls_exact(v), 0),
        )
        switches: dict[str, dict[str, Any]] = {
            "no forgetting (lambda 1)": {"lam": 1.0},
            "radius floor 0.01": {"radius_min": 0.01},
            "covariance reset at 2999": {"reset_covariance": EVENT - 1},
        }
        for name, change in switches.items():
            y = rls(v, **change)["delivered"]
            rows.append(_probe(case, block, "rls", name, y, 0))
        y = rls(v[2:], lags=(float(v[1]), float(v[0])))["delivered"]
        rows.append(_probe(case, block, "rls", "measured first lags", y, 2))
        for start in (1000, 1500, 2000, 2500, 2900):
            name = f"restart at {start}"
            y = rls(v[start:])["delivered"]
            rows.append(_probe(case, block, "rls", name, y, start))
            rows.append(_probe(case, block, "zcd", name, zcd(v[start:])[0], start))
        rows.append(
            _probe(
                case,
                block,
                "zcd",
                "fraction 0.5",
                zcd(v, fraction=0.5)[0],
                0,
            ),
        )
        for level in (0.05, 0.1):
            y = zcd(v, arm_pu=level)[0]
            rows.append(_probe(case, block, "zcd", f"arming at -{level} pu", y, 0))
    return rows


def excursions() -> list[Row]:
    """Locate each flagged run of the delivered output and classify it."""
    rows: list[Row] = []
    for case, block in INPUTS:
        _, v, ref = record(case, block)
        clean, _ = split(case, block)
        state = rls(v)
        for a, b in runs(outside(state["delivered"])):
            peak = a + int(np.argmax(state["delivered"][a:b]))
            if b < EVENT:
                category, mechanism = "initialization", "zero lags at the first samples"
            elif a >= EVENT:
                category = "tracking"
                mechanism = "amplitude step violates the AR(2) model"
            else:
                category = "noise bias"
                mechanism = "noise in the AR(2) regressors, before the event"
            rows.append(
                dict(
                    case=case,
                    block=block,
                    method="rls",
                    start=a,
                    stop=b,
                    duration_ms=(b - a) * 1000 / FS,
                    peak_sample=peak,
                    raw_hz=float(state["raw"][peak]),
                    accepted_hz=float(state["delivered"][peak]),
                    reference_hz=float(ref[peak]),
                    category=category,
                    mechanism=mechanism,
                ),
            )
        y, cross, delivery = zcd(v)
        roots = true_roots(clean)
        for a, b in runs(outside(y)):
            peak = a + int(np.argmax(y[a:b]))
            k = int(np.searchsorted(delivery, peak, side="right")) - 1
            near = [
                min(roots, key=lambda item: abs(item[0] - c))
                for c in cross[k - 1 : k + 1]
            ]
            gap = float(cross[k] - cross[k - 1])
            same = near[0] == near[1]
            rows.append(
                dict(
                    case=case,
                    block=block,
                    method="zcd",
                    start=a,
                    stop=b,
                    duration_ms=(b - a) * 1000 / FS,
                    peak_sample=peak,
                    raw_hz=zcd_exact(v, int(delivery[k - 1]), int(delivery[k])),
                    accepted_hz=float(y[peak]),
                    reference_hz=float(ref[peak]),
                    category="timing",
                    mechanism=(
                        f"two detections of one {near[0][1]} zero"
                        if same
                        else f"{near[0][1]} zero then {near[1][1]} zero"
                    ),
                    interval_samples=gap,
                    first_offset_samples=float(cross[k - 1] - near[0][0]),
                    second_offset_samples=float(cross[k] - near[1][0]),
                ),
            )
    return rows


def deliver(
    model: RLSEstimator,
    t: Floats,
    v: Floats,
) -> tuple[Floats, NDArray[np.bool_], Floats]:
    """Return output, mask and the frequency of each fit before its limit.

    The registered RLS clips each fit to [40, 80] Hz before averaging. The raw
    column shows what it clipped. It is NaN between fits and for |a1| > 2.
    """
    hz, raw = np.empty(len(v)), np.full(len(v), np.nan)
    valid = np.empty(len(v), dtype=bool)
    for i, (x, s) in enumerate(zip(v.tolist(), t.tolist(), strict=True)):
        before = model._theta
        o = model.update(x, s)
        hz[i], valid[i] = o.frequency_hz, o.valid
        half = float(model._theta[0]) / 2
        if model._theta is not before and abs(half) <= 1:
            raw[i] = math.acos(half) / (2 * math.pi * model._dt_eff)
    return hz, valid, raw


def samples() -> list[Row]:
    """Raw and accepted outputs side by side around each flagged run."""
    rows: list[Row] = []
    for case, block in INPUTS:
        t, v, ref = record(case, block)
        state = rls(v)
        held, cross, delivery = zcd(v)
        candidate = np.full(N, np.nan)
        candidate[delivery[1:]] = FS / np.diff(cross)
        model = RLSEstimator(config=dict(CORRECTED_RLS))
        rls_hz, rls_ok, rls_raw = deliver(model, t, v)
        zero = ZeroCrossingEstimator(dict(CORRECTED_ZCD))
        zero_hz, zero_ok, zero_raw, decision = [], [], [], []
        for x, s in zip(v.tolist(), t.tolist(), strict=True):
            o = zero.update(x, s)
            zero_hz.append(o.frequency_hz)
            zero_ok.append(o.valid)
            zero_raw.append(np.nan if zero.candidate_hz is None else zero.candidate_hz)
            decision.append(zero.decision)
        keep: set[int] = set()
        flags = outside(state["delivered"]), outside(held)
        if case == "F16":
            keep.update(range(0, 130, 5))
            keep.update(range(EVENT - 5, EVENT + 121))
            keep.update(range(EVENT + 121, EVENT + 700, 10))
        else:
            keep.update(range(850, 1000, 10))
            keep.update(range(1000, N, 100))
            for a, b in runs(flags[1]):
                keep.update(range(a - 4, a + 5))
                keep.update(range(b - 2, min(b + 2, N)))
        near = {i + k for i in keep for k in range(-9, 10)}
        keep.update(near.intersection(np.flatnonzero(np.isfinite(rls_raw)).tolist()))
        for i in sorted(keep):
            rows.append(
                dict(
                    case=case,
                    block=block,
                    sample=i,
                    time_ms=(i - EVENT) * 1000 / FS,
                    voltage_pu=float(v[i]),
                    reference_hz=float(ref[i]),
                    p03_rls_raw_hz=float(state["raw"][i]),
                    p03_rls_real_poles=bool(np.isnan(state["raw"][i])),
                    p03_rls_radius=float(state["radius"][i]),
                    p03_rls_projected_hz=float(state["projected"][i]),
                    p03_rls_accepted_hz=float(state["delivered"][i]),
                    p03_rls_flag_0_120=bool(flags[0][i]),
                    corrected_rls_raw_hz=float(rls_raw[i]),
                    corrected_rls_hz=float(rls_hz[i]),
                    corrected_rls_valid=bool(rls_ok[i]),
                    p03_zcd_raw_hz=float(candidate[i]),
                    p03_zcd_accepted_hz=float(held[i]),
                    p03_zcd_flag_0_120=bool(flags[1][i]),
                    corrected_zcd_raw_hz=float(zero_raw[i]),
                    corrected_zcd_decision=decision[i],
                    corrected_zcd_hz=float(zero_hz[i]),
                    corrected_zcd_valid=bool(zero_ok[i]),
                ),
            )
    return rows


def arithmetic() -> list[Row]:
    """Tests of the numerical and sampling explanations."""
    rows: list[Row] = []

    def add(case: str, block: int, quantity: str, value: float) -> None:
        rows.append(dict(case=case, block=block, quantity=quantity, value=value))

    for case, block in INPUTS:
        t, v, _ = record(case, block)
        clean, _ = split(case, block)
        state = rls(v)
        y, _, delivery = zcd(v)
        exact = [zcd_exact(v, a, b) for a, b in pairwise(delivery)]
        gap = np.diff(v)[delivery - 1]
        a1, a2, oscillates = batch_poles(v[:EVENT])
        b1, b2, _ = batch_poles(clean[:EVENT])
        values = {
            "rls float minus 50-digit, largest, Hz": np.abs(
                state["delivered"] - rls_exact(v),
            ).max(),
            "rls smallest gain denominator": state["denominator"].min(),
            "rls largest covariance condition": state["condition"].max(),
            "rls real-pole samples after the event": np.isnan(
                state["raw"][EVENT:],
            ).sum(),
            "rls samples at the radius floor after the event": (
                state["radius"][EVENT:] < 0.95
            ).sum(),
            "rls batch a1 before the event": a1,
            "rls batch a2 before the event": a2,
            "rls batch poles oscillate": oscillates,
            "rls batch a1 without noise": b1,
            "rls batch a2 without noise": b2,
            "zcd float minus rational, largest relative": np.abs(
                y[delivery[1:]] / np.array(exact) - 1,
            ).max(),
            "zcd smallest voltage difference at a crossing, pu": gap.min(),
            "nonfinite input samples": (~np.isfinite(v)).sum(),
            "largest deviation from a uniform grid, s": np.abs(
                np.diff(t) - 1 / FS,
            ).max(),
        }
        for name, value in values.items():
            add(case, block, name, float(value))
    return rows


def parity(p03: Path | None, campaign: Path | None) -> list[Row]:
    """Compare the diagnostics with the pinned source and the stored traces."""
    rows: list[Row] = []
    if p03 is not None:
        from scripts.p03_plain import predict
    for case, block in INPUTS:
        t, v, _ = record(case, block)
        own = {"rls": rls(v)["delivered"], "zcd": zcd(v)[0]}
        stored: dict[str, Floats] = {}
        if campaign is not None:
            with np.load(campaign / "traces" / f"{case}-{block:02}.npz") as d:
                if str(d["input_sha256"]) != frozen.array_hash(v):
                    raise ValueError("The stored trace used another input")
                stored = {m: d["predictions"][MODULES.index(m)] for m in own}
        for method, hz in own.items():
            row: Row = dict(case=case, block=block, method=method)
            if p03 is not None:
                source = predict(p03, method, t, v)
                row["diagnostic_minus_source_hz"] = float(np.abs(hz - source).max())
                if stored:
                    row["source_bits_equal_stored"] = bool(
                        np.array_equal(source, stored[method]),
                    )
            if stored:
                row["diagnostic_minus_stored_hz"] = float(
                    np.abs(hz - stored[method]).max(),
                )
            rows.append(row)
    return rows


def text(rows: list[Row]) -> str:
    """Write a CSV. An absent number is empty and never replaced."""
    names = list(dict.fromkeys(k for row in rows for k in row))
    stream = io.StringIO()
    writer = csv.DictWriter(stream, names, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow(
            {
                k: (
                    ""
                    if x is None or (isinstance(x, float) and math.isnan(x))
                    else f"{x:.9g}" if isinstance(x, float) else x
                )
                for k, x in row.items()
            },
        )
    return stream.getvalue()


def close(a: str, b: str, rtol: float = 1e-6, atol: float = 1e-6) -> bool:
    """Compare two CSV texts, numbers with a tolerance and labels exactly."""
    x, y = list(csv.reader(io.StringIO(a))), list(csv.reader(io.StringIO(b)))
    if [len(r) for r in x] != [len(r) for r in y]:
        return False
    for p, q in zip(
        (c for r in x for c in r),
        (c for r in y for c in r),
        strict=True,
    ):
        if p != q:
            try:
                if not math.isclose(float(p), float(q), rel_tol=rtol, abs_tol=atol):
                    return False
            except ValueError:
                return False
    return True


TABLES = {
    "excursions.csv": excursions,
    "interventions.csv": interventions,
    "arithmetic.csv": arithmetic,
    "samples.csv": samples,
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=EVIDENCE)
    parser.add_argument("--check", action="store_true", help="compare, write nothing")
    parser.add_argument("--p03", type=Path, help="Git checkout with the pinned source")
    parser.add_argument("--campaign", type=Path, help="209-v1 folder with traces/")
    args = parser.parse_args()
    tables = {name: text(build()) for name, build in TABLES.items()}
    if args.p03 or args.campaign:
        tables["parity.csv"] = text(parity(args.p03, args.campaign))
    failed = False
    for name, body in tables.items():
        path = args.output / name
        if args.check:
            same = path.is_file() and close(body, path.read_text(encoding="utf-8"))
            print(f"{name}: {'ok' if same else 'DIFFERENT'}")
            failed |= not same
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8", newline="\n")
            print(f"{name}: {body.count(chr(10)) - 1} rows")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
