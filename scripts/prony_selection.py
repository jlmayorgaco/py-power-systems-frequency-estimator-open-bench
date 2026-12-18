"""Prony selector study 251-v1. Run with python -m scripts.prony_selection --help."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import platform
import subprocess
from time import perf_counter

import numpy as np
from threadpoolctl import threadpool_limits

FS = 10000
VERSION = "251-energy-v1"
RANK_RTOL = 1e-6
PAIR_ATOL = 1e-7
TIE_RTOL = 1e-10
# Fixed before evaluation. Each seed changes phase, frequencies and noise.
SEEDS = (25131, 25179)
CASES = ("tone", "near_rank", "damped", "step", "harmonic", "interharmonic", "absent")


def select(frame, order=4):
    """Return a complete pole ledger for radius and paired fitted-power selection."""
    if np.ma.isMaskedArray(frame) or np.asarray(frame).dtype.kind not in "fiu":
        raise ValueError("Expected unmasked real samples")
    frame = np.asarray(frame, dtype=float)
    if frame.ndim != 1 or len(frame) < 12 or not np.isfinite(frame).all():
        raise ValueError("Expected a finite one-dimensional frame of length >= 12")
    if type(order) is not int or order < 2 or order > 10 or order >= len(frame) // 2:
        raise ValueError("Invalid order")
    rows = len(frame) // 2
    hankel = np.ascontiguousarray(
        np.lib.stride_tricks.sliding_window_view(frame, len(frame) - rows + 1),
    )
    u, s, _ = np.linalg.svd(hankel, full_matrices=False)
    if s[0] <= 0:
        return dict(version=VERSION, rank=0, poles=[], radius_hz=None, energy_hz=None)
    rank = max(2, min(order, int(np.sum(s > RANK_RTOL * s[0]))))
    sub = u[:, :rank]
    shift = np.linalg.lstsq(sub[:-1], sub[1:], rcond=RANK_RTOL)[0]
    poles = np.linalg.eigvals(shift.astype(complex))
    # Normalize rapidly growing columns at the last sample. Translating
    # the exponent only changes column scale and phase, not fitted power.
    exponents = np.arange(len(frame))[:, None]
    anchor = np.where(
        np.log(np.maximum(1.0, abs(poles))) * (len(frame) - 1) > 300,
        len(frame) - 1,
        0,
    )
    basis = poles[None, :] ** (exponents - anchor)
    norms = np.linalg.norm(basis, axis=0)
    coeff = np.linalg.lstsq(basis / np.where(norms > 0, norms, 1), frame, rcond=1e-10)[
        0
    ]
    powers = abs(coeff) ** 2
    ledger = []
    for i, pole in enumerate(poles):
        hz = float(np.angle(pole) * FS / (2 * np.pi))
        radius = float(abs(pole))
        matches = [
            j
            for j in range(len(poles))
            if j != i and abs(poles[j] - pole.conjugate()) <= PAIR_ATOL
        ]
        pair = (
            min(matches, key=lambda j: (abs(poles[j] - pole.conjugate()), j))
            if matches
            else None
        )
        reason = "eligible"
        if not 10 <= hz <= 120:
            reason = "outside_positive_band"
        elif not 0.5 <= radius <= 1.5:
            reason = "radius"
        elif pair is None:
            reason = "unpaired"
        ledger.append(
            dict(
                index=i,
                hz=hz,
                radius=radius,
                power=float(powers[i]),
                pair=pair,
                reason=reason,
                pair_power=(
                    float(powers[i] + powers[pair]) if pair is not None else None
                ),
            ),
        )
    # Historical selector has no pairing requirement and preserves eigensolver order on ties.
    old = [p for p in ledger if 10 <= p["hz"] <= 120 and 0.5 <= p["radius"] <= 1.5]
    radial = max(old, key=lambda p: p["radius"], default=None)
    eligible = [p for p in ledger if p["reason"] == "eligible"]
    chosen = None
    if eligible:
        best = max(p["pair_power"] for p in eligible)
        tied = [
            p
            for p in eligible
            if best - p["pair_power"] <= TIE_RTOL * max(best, 1e-300)
        ]
        chosen = min(tied, key=lambda p: (p["hz"], p["index"]))
    for p in ledger:
        p["selected_radius"] = p is radial
        p["selected_energy"] = p is chosen
    return dict(
        version=VERSION,
        rank=rank,
        singular_ratios=(s[: min(8, len(s))] / s[0]).tolist(),
        poles=ledger,
        radius_hz=radial["hz"] if radial else None,
        energy_hz=chosen["hz"] if chosen else None,
    )


def signal(case, seed):
    """Known target is the fundamental phase derivative, excluding amplitude jumps."""
    rng = np.random.Generator(np.random.PCG64(seed))
    t = np.arange(4001) / FS
    f = 59 + 2 * rng.random()
    phase = rng.uniform(-np.pi, np.pi)
    theta = 2 * np.pi * f * t + phase
    x = np.cos(theta)
    ref = np.full(len(t), f)
    if case == "near_rank":
        x += 1e-7 * np.cos(2 * np.pi * 93 * t)
    elif case == "damped":
        x += (
            0.55
            * np.exp(-np.maximum(t - 0.2, 0) / 0.025)
            * np.cos(2 * np.pi * 94 * t + 0.4)
        )
    elif case == "step":
        x[t >= 0.2] *= 0.55
    elif case == "harmonic":
        x += 0.25 * np.cos(3 * theta)
    elif case == "interharmonic":
        x += 0.65 * np.cos(2 * np.pi * 83 * t + 0.2)
    elif case == "absent":
        x[:] = 0
        ref[:] = np.nan
    elif case != "tone":
        raise ValueError(case)
    if case != "absent":
        x += rng.normal(0, 1e-5, len(t))
    return t, x, ref


def stream(x, length=333, order=4, hop=10, first=None, ledger=None):
    """Hold each estimate until the next actual update. Startup is unavailable."""
    out = np.full((len(x), 2), np.nan)
    updates = []
    start = length - 1 if first is None else first
    if start < length - 1 or hop < 1:
        raise ValueError("Invalid update schedule")
    for end in range(start, len(x), hop):
        result = select(x[end - length + 1 : end + 1], order)
        if ledger is not None:
            ledger.append(dict(end=end, result=result))
        stop = min(end + hop, len(x))
        for j, key in enumerate(("radius_hz", "energy_hz")):
            if result[key] is not None:
                out[end:stop, j] = result[key]
        updates.append(end)
    return out, np.asarray(updates, dtype=int)


def delivery_masks(y, updates):
    """Distinguish a scheduled attempt from an accepted fit for each selector."""
    scheduled = np.zeros(len(y), dtype=bool)
    scheduled[updates] = True
    valid = np.isfinite(y)
    return dict(
        valid=valid,
        scheduled=scheduled,
        update_mask=valid & scheduled[:, None],
        held_mask=valid & ~scheduled[:, None],
    )


def metrics(y, ref):
    valid = np.isfinite(y)
    known = valid & np.isfinite(ref)
    err = abs(y[known] - ref[known])
    return dict(
        slots=len(y),
        valid=int(valid.sum()),
        coverage=float(valid.mean()),
        known=int(known.sum()),
        error_exceedance_1hz=float((err > 1).mean()) if len(err) else None,
        peak_hz=float(err.max()) if len(err) else None,
        p95_hz=float(np.percentile(err, 95)) if len(err) else None,
    )


def confusion(y, ref, competitor):
    """Nearest known frequency on samples with a defined competing component."""
    if competitor is None:
        return dict(confusion_slots=0, confusion_rate=None)
    mask = np.isfinite(y) & np.isfinite(ref) & np.isfinite(competitor)
    n = int(mask.sum())
    wrong = abs(y[mask] - competitor[mask]) < abs(y[mask] - ref[mask])
    return dict(confusion_slots=n, confusion_rate=float(wrong.mean()) if n else None)


def competitor_for(case, ref):
    if case == "harmonic":
        return 3 * ref
    hz = {"near_rank": 93, "damped": 94, "interharmonic": 83}.get(case)
    return np.full_like(ref, hz) if hz is not None else None


def run(output):
    from openfreqbench.application.control_audit import fixture

    if output.exists():
        raise FileExistsError(output)
    output.mkdir(parents=True)
    _, sag = fixture("sag")
    diagnostic = select(sag[2069 - 332 : 2070])
    t, nominal = fixture("nominal")
    near_rank_230 = select((nominal + 1e-7 * np.cos(2 * np.pi * 93 * t))[1737:2070])
    cross = []
    for order in (2, 4, 6):
        for length in (333, 512):
            for end in (2047, 2069):
                cross.append(
                    dict(
                        order=order,
                        length=length,
                        end=end,
                        result=select(sag[end - length + 1 : end + 1], order),
                    ),
                )
    rows = []
    for seed in SEEDS:
        for case in CASES:
            t, x, ref = signal(case, seed)
            for hop in (10, 32):
                first = 339 if hop == 10 else 511
                ledger = []
                started = perf_counter()
                y, updates = stream(x, hop=hop, first=first, ledger=ledger)
                seconds = perf_counter() - started
                competitor = competitor_for(case, ref)
                np.savez_compressed(
                    output / f"{seed}-{case}-hop{hop}.npz",
                    time=t,
                    voltage=x,
                    reference=ref,
                    output=y,
                    updates=updates,
                    **delivery_masks(y, updates),
                    ledger_json=np.array(json.dumps(ledger, allow_nan=False)),
                    competitor=np.array([]) if competitor is None else competitor,
                )
                for col, method in enumerate(("radius", VERSION)):
                    for scope, idx in (
                        ("slots", np.arange(len(x))),
                        ("updates", updates),
                    ):
                        comp = None if competitor is None else competitor[idx]
                        rows.append(
                            dict(
                                seed=seed,
                                case=case,
                                hop=hop,
                                scope=scope,
                                method=method,
                                first_update=first,
                                last_update=int(updates[-1]),
                                updates=len(updates),
                                stream_seconds=seconds,
                                **confusion(y[idx, col], ref[idx], comp),
                                **metrics(y[idx, col], ref[idx]),
                            ),
                        )
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"],
        cwd=Path(__file__).resolve().parents[1],
        text=True,
    ).strip()
    source_sha256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    (output / "study.json").write_text(
        json.dumps(
            dict(
                version=VERSION,
                revision=revision,
                source_sha256=source_sha256,
                python=platform.python_version(),
                numpy=np.__version__,
                fs=FS,
                seeds=SEEDS,
                diagnostic=diagnostic,
                near_rank_230=near_rank_230,
                cross=cross,
                streams=rows,
            ),
            indent=2,
            allow_nan=False,
        )
        + "\n",
        encoding="utf-8",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        run(args.output)


if __name__ == "__main__":
    main()
