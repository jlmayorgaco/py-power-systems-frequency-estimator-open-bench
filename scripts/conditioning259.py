"""Prospective voltage conditioning and bounded-age study for issue 259."""

from __future__ import annotations

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from scipy.signal import firwin, lfilter
from scripts.noise225 import noise_record, phase_draw
from threadpoolctl import threadpool_limits

FS = 10000
N = 6000
START = 2000
EVENT = 3000
AGES = (100, 500, 2000)
NOMINALS = (50, 60)
SIGNALS = ("tone", "step", "ramp_up", "ramp_down", "sag")
NOISE = ("clean", "gaussian", "ar1", "clustered")
TAPS = firwin(101, 120, fs=FS)


def signal(kind, nominal, seed):
    t = np.arange(N) / FS
    u = np.maximum(t - EVENT / FS, 0)
    delta = np.zeros(N)
    cycles = nominal * t
    if kind == "step":
        delta = 3 * (t >= EVENT / FS)
        cycles = cycles + 3 * u
    elif kind in ("ramp_up", "ramp_down"):
        slope = 4 if kind == "ramp_up" else -4
        delta = slope * u
        cycles = cycles + slope * u**2 / 2
    elif kind not in ("tone", "sag"):
        raise ValueError(kind)
    amplitude = np.ones(N)
    if kind == "sag":
        amplitude[EVENT:4000] = 0.3
    return amplitude * np.sin(phase_draw(seed) + 2 * np.pi * cycles), nominal + delta


def invert(v):
    """Unclipped backward energies and decisions, with 252 thresholds."""
    v = np.asarray(v)
    px = np.full(len(v), np.nan)
    py = np.full(len(v), np.nan)
    arg = np.full(len(v), np.nan)
    raw = np.full(len(v), np.nan)
    codes = np.zeros(len(v), dtype=np.uint8)
    if len(v) < 4:
        return px, py, arg, raw, codes
    a, b, c, x = v[:-3], v[1:-2], v[2:-1], v[3:]
    px[3:] = c * c - b * x
    u, w, z = b - a, c - b, x - c
    py[3:] = w * w - u * z
    good = (np.abs(px) > 1e-10) & (py >= 0)
    codes[3:] = 2
    arg[good] = 1 - py[good] / (2 * px[good])
    codes[good] = 3
    domain = good & (arg >= -1) & (arg <= 1)
    raw[domain] = np.arccos(arg[domain]) * FS / (2 * np.pi)
    codes[domain] = 4
    fresh = domain & (raw >= 10) & (raw <= 120)
    codes[fresh] = 1
    return px, py, arg, raw, codes


def stream(v, missing=None):
    """252 EMA on accepted candidates; explicit age and reset at gaps."""
    if missing is None:
        missing = np.zeros(len(v), dtype=bool)
    hz = np.full(len(v), np.nan)
    age = np.full(len(v), -1, dtype=int)
    codes = np.zeros(len(v), dtype=np.uint8)
    edges = np.diff(np.r_[False, ~missing, False].astype(int))
    for lo, hi in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)):
        _, _, _, raw, code = invert(v[lo:hi])
        codes[lo:hi] = code
        fresh = np.flatnonzero(code == 1)
        if not len(fresh):
            continue
        # EMA initialized at 60 Hz, exactly the default 252 initial value.
        values, _ = lfilter([0.01], [1, -0.99], raw[fresh], zi=[0.99 * 60])
        index = np.arange(hi - lo)
        last = np.searchsorted(fresh, index, side="right") - 1
        valid = last >= 0
        hz[lo:hi][valid] = values[last[valid]]
        age[lo:hi][valid] = index[valid] - fresh[last[valid]]
    return hz, age, codes


def delivered(hz, age, limit):
    return np.where((age >= 0) & (age <= limit), hz, np.nan)


def longest(mask):
    edges = np.diff(np.r_[False, mask, False].astype(int))
    return int(
        np.max(np.flatnonzero(edges == -1) - np.flatnonzero(edges == 1), initial=0),
    )


def metrics(hz, age, codes, truth, slope):
    valid = np.isfinite(hz)
    error = hz[valid] - truth[valid]
    return dict(
        fresh=int((codes == 1).sum()),
        longest_held=longest(valid & (codes != 1)),
        missing=int((~valid).sum()),
        coverage=float(valid.mean()),
        first_fresh=int(np.flatnonzero(codes == 1)[0]) if np.any(codes == 1) else None,
        mean_age=(
            float(age[valid & (age >= 0)].mean())
            if (valid & (age >= 0)).any()
            else None
        ),
        rmse=float(np.sqrt(np.mean(error**2))) if valid.any() else None,
        p95=float(np.percentile(abs(error), 95)) if valid.any() else None,
        peak=float(abs(error).max()) if valid.any() else None,
        lag_s=float(np.mean(error) / slope) if valid.any() and slope else None,
    )


def write_csv(path, rows):
    if rows:
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


def run(out):
    out.mkdir(parents=True, exist_ok=True)
    registered = (
        Path(__file__).resolve().parents[1] / "docs/next/protocols/conditioning259.json"
    )
    protocol_text = registered.read_text(encoding="utf-8")
    if (
        sha256(protocol_text.encode()).hexdigest()
        != "9c8a407e156e7b6463074448897ad99b4bc4cc49d67e654fa22ecddcefb9caa6"
    ):
        raise ValueError("Registered protocol digest mismatch")
    (out / "protocol.json").write_text(protocol_text, encoding="utf-8")
    protocol = json.loads(protocol_text)
    if protocol["schema"] != "conditioning259-v1":
        raise ValueError("Protocol mismatch")
    rows, pairs, post_lag = [], [], []
    for block in range(60):
        seed = 259000 + block
        noises = {k: noise_record(k, N, seed, snr_db=40, fs=FS)[0] for k in NOISE}
        for nominal in NOMINALS:
            for kind in SIGNALS:
                signal_v, truth = signal(kind, nominal, seed)
                slope = 4 if kind == "ramp_up" else -4 if kind == "ramp_down" else 0
                for noise in NOISE:
                    v = signal_v + noises[noise]
                    streams = {}
                    for arm, voltage in (("raw", v), ("fir", lfilter(TAPS, [1], v))):
                        streams[arm] = stream(voltage)
                    for limit in AGES:
                        outputs = {}
                        for arm, (hz, age, code) in streams.items():
                            d = delivered(hz, age, limit)[START:]
                            outputs[arm] = d
                            codes = code[START:]
                            row = dict(
                                block=block,
                                nominal=nominal,
                                signal=kind,
                                noise=noise,
                                arm=arm,
                                age_limit=limit,
                            )
                            row.update(
                                metrics(d, age[START:], codes, truth[START:], slope),
                            )
                            row.update(
                                startup=int((codes == 0).sum()),
                                energy=int((codes == 2).sum()),
                                domain=int((codes == 3).sum()),
                                range=int((codes == 4).sum()),
                            )
                            rows.append(row)
                            if slope:
                                post = delivered(hz, age, limit)[EVENT:]
                                valid = np.isfinite(post)
                                error = post[valid] - truth[EVENT:][valid]
                                post_lag.append(
                                    dict(
                                        block=block,
                                        nominal=nominal,
                                        signal=kind,
                                        noise=noise,
                                        arm=arm,
                                        age_limit=limit,
                                        delivered=int(valid.sum()),
                                        denominator=N - EVENT,
                                        lag_s=(
                                            float(error.mean() / slope)
                                            if valid.any()
                                            else None
                                        ),
                                    ),
                                )
                        shared = np.isfinite(outputs["raw"]) & np.isfinite(
                            outputs["fir"],
                        )
                        eligible = shared.mean() >= 0.95
                        target = truth[START:][shared]
                        errors = {
                            a: abs(d[shared] - target) for a, d in outputs.items()
                        }

                        def diff(f, errors=errors, shared=shared):
                            return (
                                float(f(errors["fir"]) - f(errors["raw"]))
                                if shared.any()
                                else None
                            )

                        pairs.append(
                            dict(
                                block=block,
                                nominal=nominal,
                                signal=kind,
                                noise=noise,
                                age_limit=limit,
                                shared=int(shared.sum()),
                                denominator=N - START,
                                eligible=bool(eligible),
                                rmse_delta=diff(lambda e: np.sqrt(np.mean(e**2))),
                                p95_delta=diff(lambda e: np.percentile(e, 95)),
                                peak_delta=diff(np.max),
                            ),
                        )
    write_csv(out / "blocks.csv", rows)
    write_csv(out / "pairs.csv", pairs)
    write_csv(out / "post-lag.csv", post_lag)
    summarize(out, pairs)
    controls(out)
    fixtures(out)
    plots(out)


def summarize(out, pairs):
    from collections import defaultdict

    groups = defaultdict(list)
    for row in pairs:
        groups[
            tuple(row[k] for k in ("nominal", "signal", "noise", "age_limit"))
        ].append(row)
    rng = np.random.default_rng(259999)
    result = []
    for key, group in groups.items():
        ok = [r for r in group if r["eligible"]]
        record = dict(zip(("nominal", "signal", "noise", "age_limit"), key))
        record.update(
            blocks=len(group),
            eligible=len(ok),
            shared=sum(r["shared"] for r in group),
            denominator=sum(r["denominator"] for r in group),
        )
        for metric in ("rmse_delta", "p95_delta", "peak_delta"):
            x = np.array([r[metric] for r in ok], dtype=float)
            if len(x):
                means = x[rng.integers(0, len(x), (2000, len(x)))].mean(axis=1)
                record.update(
                    {
                        metric: float(x.mean()),
                        metric + "_lo": float(np.percentile(means, 2.5)),
                        metric + "_hi": float(np.percentile(means, 97.5)),
                    },
                )
            else:
                record.update(
                    {metric: None, metric + "_lo": None, metric + "_hi": None},
                )
        result.append(record)
    write_csv(out / "summary.csv", result)


def controls(out):
    rows = []
    v, truth = signal("ramp_up", 60, 259000)
    missing = np.zeros(N, dtype=bool)
    missing[3500:4500] = True
    missing[5500:] = True
    for kind, voltage, gap in (
        ("flat", np.zeros(N), None),
        ("dropout", v, missing),
        ("frozen", v, None),
    ):
        hz, age, code = stream(voltage, gap)
        for limit in AGES:
            d = delivered(hz, age, limit)
            if kind == "frozen":
                d[:] = 60
                age = np.full(N, -1)
                code = np.zeros(N, dtype=np.uint8)
            row = dict(control=kind, age_limit=limit)
            row.update(metrics(d[START:], age[START:], code[START:], truth[START:], 4))
            rows.append(row)
    write_csv(out / "controls.csv", rows)
    rows = []
    for nominal in NOMINALS:
        v, _ = signal("tone", nominal, 259000)
        for amplitude in (0.5, 1, 2):
            px, py, _, raw, code = invert(amplitude * v)
            idx = np.flatnonzero(code == 1)
            rows.append(
                dict(
                    nominal=nominal,
                    amplitude=amplitude,
                    accepted=len(idx),
                    px=float(np.nanmean(px)),
                    py=float(np.nanmean(py)),
                    raw_hz=float(np.nanmean(raw[idx])) if len(idx) else None,
                ),
            )
    write_csv(out / "scaling.csv", rows)


def fixtures(out):
    """Preserve unclipped energies and decisions for the first registered block."""
    dest = out / "fixtures"
    dest.mkdir(exist_ok=True)
    for nominal in NOMINALS:
        for kind in SIGNALS:
            signal_v, truth = signal(kind, nominal, 259000)
            for noise in NOISE:
                n, active = noise_record(noise, N, 259000, snr_db=40, fs=FS)
                v = signal_v + n
                arrays = dict(voltage=v, truth=truth, active=active)
                for arm, voltage in (("raw", v), ("fir", lfilter(TAPS, [1], v))):
                    px, py, arg, candidate, code = invert(voltage)
                    hz, age, _ = stream(voltage)
                    for key, value in dict(
                        voltage=voltage,
                        px=px,
                        py=py,
                        arg=arg,
                        candidate=candidate,
                        code=code,
                        hz=hz,
                        age=age,
                    ).items():
                        arrays[arm + "_" + key] = value
                np.savez_compressed(dest / f"{nominal}-{kind}-{noise}.npz", **arrays)


def plots(out):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    with (out / "summary.csv").open() as f:
        rows = list(csv.DictReader(f))
    fig, ax = plt.subplots()
    for noise in NOISE:
        r = [x for x in rows if x["noise"] == noise]
        ax.plot(
            [int(x["age_limit"]) / FS * 1000 for x in r],
            [int(x["shared"]) / int(x["denominator"]) for x in r],
            ".",
            label=noise,
        )
    ax.set(xlabel="Age limit (ms)", ylabel="Shared coverage")
    ax.legend()
    fig.savefig(out / "coverage.svg")
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(10, 4))
    r = [x for x in rows if x["age_limit"] == "500" and x["rmse_delta"]]
    ax.plot(np.arange(len(r)), [float(x["rmse_delta"]) for x in r], ".")
    ax.axhline(0, color="black", linewidth=0.7)
    ax.set(
        xlabel="Eligible condition (nominal, signal, noise order)",
        ylabel="FIR minus raw RMSE (Hz)",
    )
    fig.tight_layout()
    fig.savefig(out / "paired.svg")
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("artifacts/conditioning259"),
    )
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        run(args.output)
