"""Offline reproduction and paired reporting for protocol 225-v1."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scripts.noise225 import estimate, noise_record, phase_draw, signal_record

ROOT = Path("artifacts/noise225")
FS = 10000
EVENT = 3000
N = 8001
WINDOWS = {
    "pre": (2800, 3000),
    "onset": (3001, 3201),
    "early": (3201, 4001),
    "middle": (4001, 6001),
    "late": (6001, 8001),
    "primary": (3001, 8001),
}


def digest(v):
    return hashlib.sha256(np.asarray(v, dtype="<f8").tobytes()).hexdigest()


def validate_pair(a, b):
    if a != b:
        raise ValueError("Mismatched paired sample identity")


def validate_seeds(p):
    if p["calibration_seed"] == p["confirmation_seed"]:
        raise ValueError("Duplicated split seeds")


def validate_distribution(power_ratio, occupancy, mean_length, kind, p):
    if abs(power_ratio - 1) > p["mc_relative_power_tolerance"]:
        raise ValueError("Unexpected power")
    if kind in ("sparse", "clustered"):
        expected = 1 / 0.99 if kind == "sparse" else 50
        if abs(occupancy - 0.01) > p["mc_occupancy_absolute_tolerance"]:
            raise ValueError("Unexpected occupancy")
        if abs(mean_length / expected - 1) > p["mc_mean_length_relative_tolerance"]:
            raise ValueError("Unexpected burst length")


def check_noise(x, active, db, kind):
    """Independent scalar summation and run extraction verify vector diagnostics."""
    power = sum(float(v) ** 2 for v in x) / len(x)
    count = sum(bool(v) for v in active)
    if not np.isclose(power, np.dot(x, x) / len(x), rtol=1e-12, atol=1e-18):
        raise ValueError("Power implementations disagree")
    runs, length = [], 0
    for flag in active:
        if flag:
            length += 1
        elif length:
            runs.append(length)
            length = 0
    changes = np.diff(np.r_[False, active, False].astype(int))
    lengths = np.flatnonzero(changes == -1) - np.flatnonzero(changes == 1)
    if int(active.sum()) != count or sum(lengths) != count:
        raise ValueError("Occupancy implementations disagree")
    return power, count, runs


def monte_carlo(p):
    results = []
    for kind in p["kinds"]:
        powers, counts, lengths = [], 0, []
        for block in range(p["mc_draws"]):
            x, active = noise_record(kind, N, [p["mc_seed"], block], snr_db=40)
            power, count, _ = check_noise(x, active, 40, kind)
            powers.append(power)
            counts += count
        # Complete lengths are computed in a second pass to avoid boundary ambiguity.
        if kind in ("sparse", "clustered"):
            lengths = []
            for block in range(p["mc_draws"]):
                _, a = noise_record(kind, N, [p["mc_seed"], block], snr_db=40)
                d = np.diff(a.astype(int))
                starts, ends = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
                if a[0]:
                    ends = ends[1:]
                if a[-1]:
                    starts = starts[:-1]
                lengths.extend((ends - starts).tolist())
        expected_length = 1 if kind == "sparse" else 50
        if kind == "sparse":
            expected_length = 1 / 0.99
        ratio = float(np.mean(powers) / (0.5e-4))
        occupancy = counts / (p["mc_draws"] * N)
        mean_length = float(np.mean(lengths)) if lengths else None
        ok = abs(ratio - 1) <= p["mc_relative_power_tolerance"]
        if kind in ("sparse", "clustered"):
            ok &= abs(occupancy - 0.01) <= p["mc_occupancy_absolute_tolerance"]
            ok &= (
                abs(mean_length / expected_length - 1)
                <= p["mc_mean_length_relative_tolerance"]
            )
        if ok:
            validate_distribution(ratio, occupancy, mean_length, kind, p)
        results.append(
            dict(
                kind=kind,
                power_ratio=ratio,
                occupancy=occupancy,
                mean_length_samples=mean_length,
                passed=bool(ok),
            ),
        )
    return results


def diagnostics(noise, active, clean, db, mode="full"):
    post = float(np.mean(noise[EVENT:] ** 2))
    signal = float(np.mean(clean[EVENT:] ** 2))
    target = db if mode in ("full", "event") else None
    expected_full = target
    if mode == "event":
        expected_full = db - 10 * np.log10((N - EVENT) / N)
    power = float(np.mean(noise**2))
    local = float(np.mean(clean**2))
    centered = noise - np.mean(noise)
    lag = (
        float(np.dot(centered[:-1], centered[1:]) / np.dot(centered, centered))
        if power
        else 0
    )
    spectrum = abs(np.fft.rfft(noise)) ** 2
    freq = np.fft.rfftfreq(len(noise), 1 / FS)
    changes = np.diff(np.r_[False, active, False].astype(int))
    lengths = np.flatnonzero(changes == -1) - np.flatnonzero(changes == 1)
    # Occupancy uses the scored (0, 20] ms window, even when noise starts at t=0.
    onset = active[slice(*WINDOWS["onset"])]
    return dict(
        noise_power=power,
        expected_snr_db=target,
        expected_full_nominal_db=expected_full,
        expected_post_local_db=(
            target + 10 * np.log10(signal / 0.5) if target is not None else None
        ),
        post_local_snr_db=10 * np.log10(signal / post) if post else None,
        post_nominal_snr_db=10 * np.log10(0.5 / post) if post else None,
        nominal_snr_db=float(10 * np.log10(0.5 / power)) if power else None,
        local_snr_db=float(10 * np.log10(local / power)) if power else None,
        local_clean_power=local,
        lag1=lag,
        low100_fraction=(
            float(spectrum[freq < 100].sum() / spectrum.sum()) if power else 0
        ),
        active_fraction=float(active.mean()),
        burst_ms=float(lengths.mean() / 10) if len(lengths) else 0,
        onset_active_fraction=float(onset.mean()),
        onset_any=bool(onset.any()),
    )


def collect(p, split):
    validate_seeds(p)
    seed = p[split + "_seed"]
    rows, diag = [], []
    for block in range(p["blocks"]):
        identity = [seed, block]
        phase = phase_draw(identity)
        noises = {
            kind: noise_record(kind, N, identity, snr_db=40) for kind in p["kinds"]
        }
        for severity in p["severities"]:
            clean, ref = signal_record(severity, phase)

            def score_case(
                kind,
                mode,
                db,
                noise,
                active,
                stress_offset=None,
                *,
                clean=clean,
                ref=ref,
                block=block,
                severity=severity,
                phase=phase,
            ):
                v = clean + noise
                key = digest(v)
                pairing = digest(np.array([seed, block, phase]))
                diag.append(
                    dict(
                        block=block,
                        severity=severity,
                        kind=kind,
                        mode=mode,
                        db=db,
                        offset=stress_offset,
                        input_sha256=key,
                        clipping_fraction=float(np.mean(abs(v) > 1.5)),
                        **diagnostics(noise, active, clean, db, mode),
                    ),
                )
                for method, window in (("demod20", 200), ("demod40", 400)):
                    err = estimate(v, window) - ref
                    for name, (lo, hi) in WINDOWS.items():
                        e = err[lo:hi]
                        rows.append(
                            dict(
                                block=block,
                                severity=severity,
                                kind=kind,
                                mode=mode,
                                db=db,
                                offset=stress_offset,
                                method=method,
                                window=name,
                                input_sha256=key,
                                pairing=pairing,
                                n=len(e),
                                rmse=float(np.sqrt(np.mean(e**2))),
                                bias=float(e.mean()),
                                p95=float(np.percentile(abs(e), 95)),
                                peak=float(abs(e).max()),
                                over_ms=float(np.count_nonzero(abs(e) > 0.5) / 10),
                            ),
                        )

            score_case("clean", "control", None, np.zeros(N), np.zeros(N, bool))
            for db in p["snr_db"]:
                for kind, (base, active) in noises.items():
                    noise = base * 10 ** ((40 - db) / 20)
                    score_case(kind, "full", db, noise, active)
                    gate = np.arange(N) >= EVENT
                    score_case(kind, "event", db, noise * gate, active & gate)
            if severity == "composite":
                jitter = (phase + np.pi) % (np.pi / 2) - np.pi / 4
                stress_phase = block % 4 * np.pi / 2 + jitter
                stress_clean, stress_ref = signal_record(severity, stress_phase)
                background, _ = noises["gaussian"]
                for offset in (-10, 0, 10, 20):
                    a = np.zeros(N, bool)
                    start = EVENT + offset * 10
                    a[start : start + 50] = True
                    noise = np.sqrt(0.2) * background + a * np.sqrt(0.8 * 0.5e-4 / 0.01)
                    score_case(
                        "locked",
                        "stress",
                        40,
                        noise,
                        a,
                        offset,
                        clean=stress_clean,
                        ref=stress_ref,
                        phase=stress_phase,
                    )
    return pd.DataFrame(rows), pd.DataFrame(diag)


def summarize(frame, p):
    group = ["severity", "kind", "mode", "db", "offset", "method", "window"]
    summary = (
        frame.groupby(group, dropna=False)
        .agg(
            blocks=("block", "count"),
            mean_rmse=("rmse", "mean"),
            tail_rmse=("rmse", lambda x: np.percentile(x, 95)),
            mean_bias=("bias", "mean"),
            mean_peak=("peak", "mean"),
            mean_over_ms=("over_ms", "mean"),
        )
        .reset_index()
    )
    base = frame[frame.kind == "gaussian"].drop(
        columns=["kind", "offset", "input_sha256"],
    )
    keys = ["block", "severity", "mode", "db", "method", "window"]
    target = frame[frame.kind.isin(p["kinds"])].copy()
    paired = target.merge(
        base,
        on=keys,
        suffixes=("", "_gaussian"),
        validate="many_to_one",
    )
    if len(paired) != len(target):
        raise ValueError("Missing paired Gaussian records")
    validate_pair(
        paired.pairing.to_numpy().tolist(),
        paired.pairing_gaussian.to_numpy().tolist(),
    )
    paired["difference"] = paired.rmse - paired.rmse_gaussian
    rng = np.random.default_rng(p["bootstrap_seed"])
    indices = rng.integers(0, p["blocks"], (p["bootstrap_reps"], p["blocks"]))
    effects = []
    for key, part in paired.groupby(group, dropna=False):
        part = part.sort_values("block")
        if not np.array_equal(part.block, np.arange(p["blocks"])):
            raise ValueError("Incomplete paired blocks")
        d = part.difference.to_numpy()
        means = d[indices].mean(axis=1)
        effects.append(
            dict(zip(group, key, strict=True))
            | dict(
                blocks=len(d),
                difference=float(d.mean()),
                lo=float(np.percentile(means, 2.5)),
                hi=float(np.percentile(means, 97.5)),
            ),
        )
    return summary, pd.DataFrame(effects)


def plot(effects, path):
    fig, axes = plt.subplots(2, 2, figsize=(11, 7), sharex=True)
    for ax, ((severity, mode), part) in zip(
        axes.flat,
        effects[(effects.window == "primary") & (effects.kind != "gaussian")].groupby(
            ["severity", "mode"],
        ),
        strict=True,
    ):
        for (kind, method), s in part.groupby(["kind", "method"]):
            s = s.sort_values("db")
            ax.errorbar(
                s.db,
                s.difference,
                yerr=[s.difference - s.lo, s.hi - s.difference],
                marker="o",
                linestyle="-" if method == "demod20" else "--",
                label=f"{kind} {method}",
                capsize=2,
            )
        ax.axhline(0, color="black", linewidth=0.6)
        ax.set_title(f"{severity} / {mode}")
        ax.set_xlabel("SNR nominal (dB)")
        ax.set_ylabel("Δ RMSE vs Gaussian (Hz)")
    axes.flat[-1].legend(fontsize=6)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--split",
        choices=["calibration", "confirmation"],
        default="confirmation",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    locked = Path("docs/next/protocols/noise225.json").read_text(encoding="utf8")
    if (
        hashlib.sha256(locked.encode()).hexdigest()
        != "4697af63420dc6e087b3a482855778f21acf75342cf7776cbf2be07e3f6f36e6"
    ):
        raise ValueError("Protocol 225-v1 changed")
    p = json.loads(locked)
    out = args.output or ROOT / args.split
    out.mkdir(parents=True, exist_ok=False)
    mc = monte_carlo(p)
    (out / "mc.json").write_text(json.dumps(mc, indent=2) + "\n")
    if not all(row["passed"] for row in mc):
        raise ValueError("Monte Carlo validation failed")
    frame, diag = collect(p, args.split)
    frame.to_csv(out / "trials.csv.gz", index=False)
    diag.to_csv(out / "diagnostics.csv.gz", index=False)
    summary, effects = summarize(frame, p)
    summary.to_csv(out / "summary.csv", index=False)
    effects.to_csv(out / "paired.csv", index=False)
    plot(effects, out / "paired.svg")


if __name__ == "__main__":
    main()
