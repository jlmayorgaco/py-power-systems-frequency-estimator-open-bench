"""Validación prospectiva de cruces con protocolo y código fijados."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess

import numpy as np
from scripts.cycle260 import CrossingStream

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "docs/next/protocols/holdout260.json"
FILES = (
    "scripts/holdout260.py",
    "scripts/cycle260.py",
    "docs/next/protocols/holdout260.json",
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def locked_protocol(revision):
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError(
            "Se requiere la revisión completa registrada antes de confirmar",
        )
    hashes = {}
    for name in FILES:
        frozen = subprocess.check_output(
            ["git", "show", f"{revision}:{name}"],
            cwd=ROOT,
        )
        current = (ROOT / name).read_bytes()
        frozen = frozen.decode("utf-8-sig").replace("\r\n", "\n").encode()
        current = current.decode("utf-8-sig").replace("\r\n", "\n").encode()
        if frozen != current:
            raise ValueError(f"El archivo difiere de la revisión registrada: {name}")
        hashes[name] = sha(current)
    return json.loads(PROTOCOL.read_text(encoding="utf-8-sig")), hashes


def make_signal(fs, nominal, start, target, seed, noise, duration=0.45, event=0.2):
    """Fase continua y ruido compartido por condición dentro del bloque."""
    start = nominal if start == "nominal" else start
    phase_rng = np.random.default_rng(np.random.SeedSequence([seed, 0]))
    phase = phase_rng.uniform(0, 2 * np.pi)
    amplitude = phase_rng.uniform(0.9, 1.1)
    t = np.arange(round(duration * fs)) / fs
    cycles = start * np.minimum(t, event) + target * np.maximum(t - event, 0)
    v = amplitude * np.sin(2 * np.pi * cycles + phase)
    if noise == "gaussian40":
        rng = np.random.default_rng(np.random.SeedSequence([seed, fs, nominal, 1]))
        v = v + rng.normal(0, amplitude / np.sqrt(2) * 0.01, len(t))
    elif noise != "clean":
        raise ValueError("Ruido desconocido")
    return v, np.where(t < event, start, target), phase, start


def analytic_roots(fs, n, phase, start, target, event):
    """Raíces de fase continua, con polaridad, en índices fraccionarios."""
    end = (n - 1) / fs
    c0 = phase / (2 * np.pi)
    ce = c0 + start * event
    last = ce + target * (end - event)
    roots = []
    for k in range(math.ceil(2 * c0), math.floor(2 * last) + 1):
        cycles = k / 2
        time = (cycles - c0) / start if cycles < ce else event + (cycles - ce) / target
        roots.append((time * fs, "up" if k % 2 == 0 else "down"))
    return roots


def metrics(v, ref, phase, start, target, fs, method, event, nominal):
    if method == "frozen":
        return np.full(len(v), nominal, dtype=float), dict(
            fresh=0,
            rejected=0,
            false_accepts=0,
            over_limit=0,
            max_delay_samples=None,
            max_displacement_samples=None,
            held_ms=0.0,
        )
    model = CrossingStream(method, fs)
    trace = model.block(v)
    hz = np.array([x[0] if x[1] and x[0] is not None else np.nan for x in trace])
    onset = round(event * fs)
    held = sum(bool(x[1] and not x[2]) for x in trace[onset:]) * 1000 / fs
    roots = analytic_roots(fs, len(v), phase, start, target, event)
    # Asociar cada aceptación con una raíz de igual polaridad a <=5 muestras.
    used = set()
    false = fresh = rejected = over = 0
    delays, displacements = [], []
    for e in model.events:
        if e["index"] < round(event * fs):
            continue
        if e["decision"] == "rejected":
            rejected += 1
        if e["decision"] != "fresh":
            continue
        fresh += 1
        over += int(e["candidate_hz"] > 80 + 1e-8)
        choices = [
            (abs(e["crossing_sample"] - r), j)
            for j, (r, p) in enumerate(roots)
            if j not in used
            and p == e["polarity"]
            and abs(e["crossing_sample"] - r) <= 5
        ]
        if not choices:
            false += 1
        else:
            _, j = min(choices)
            used.add(j)
            delays.append(e["index"] - roots[j][0])
            displacements.append(abs(e["crossing_sample"] - roots[j][0]))
    return hz, dict(
        fresh=fresh,
        rejected=rejected,
        false_accepts=false,
        over_limit=over,
        max_delay_samples=max(delays) if delays else None,
        max_displacement_samples=max(displacements) if displacements else None,
        held_ms=held,
    )


def summarize(hz, ref, start):
    valid = np.isfinite(hz[start:])
    err = hz[start:][valid] - ref[start:][valid]
    return dict(
        coverage=float(valid.mean()),
        missing_ms=int((~valid).sum()),
        rmse_hz=float(np.sqrt(np.mean(err**2))) if len(err) else None,
        peak_hz=float(np.max(np.abs(err))) if len(err) else None,
        p95_hz=float(np.percentile(np.abs(err), 95)) if len(err) else None,
    )


def paired(a, b, ref, start, cfg):
    mask = np.isfinite(a[start:]) & np.isfinite(b[start:])
    count = int(mask.sum())
    if count < cfg["coverage_min"] * len(mask):
        return count, None

    def rmse(x):
        return np.sqrt(np.mean((x[start:][mask] - ref[start:][mask]) ** 2))

    return count, float(rmse(a) - rmse(b))


def interval(values, cfg):
    if len(values) < cfg["min_pairs"]:
        return None, None, None
    x = np.asarray(values)
    rng = np.random.default_rng(cfg["bootstrap_seed"])
    means = x[rng.integers(0, len(x), size=(cfg["bootstrap_draws"], len(x)))].mean(
        axis=1,
    )
    lo, hi = np.percentile(means, [2.5, 97.5])
    return float(x.mean()), float(lo), float(hi)


def run(output, revision):
    cfg, hashes = locked_protocol(revision)
    output.mkdir(parents=True, exist_ok=False)
    rows, contrasts, examples = [], {}, {}
    for seed in range(cfg["seed_start"], cfg["seed_start"] + cfg["blocks"]):
        for fs in cfg["sample_rates"]:
            for nominal in cfg["nominals"]:
                for initial, target in cfg["transitions"]:
                    for noise in cfg["noise"]:
                        v, ref, phase, start = make_signal(
                            fs,
                            nominal,
                            initial,
                            target,
                            seed,
                            noise,
                            cfg["duration_s"],
                            cfg["event_s"],
                        )
                        onset = round(cfg["event_s"] * fs)
                        key = (fs, nominal, str(initial), target, noise)
                        common = dict(
                            fs=fs,
                            nominal=nominal,
                            initial=initial,
                            target=target,
                            noise=noise,
                            seed=seed,
                            input_sha256=sha(v.astype("<f8").tobytes()),
                        )
                        streams = {}
                        for method in (*cfg["methods"], "frozen"):
                            hz, stats = metrics(
                                v,
                                ref,
                                phase,
                                start,
                                target,
                                fs,
                                method,
                                cfg["event_s"],
                                nominal,
                            )
                            streams[method] = hz
                            summary = summarize(hz, ref, onset)
                            summary["missing_ms"] = summary["missing_ms"] * 1000 / fs
                            rows.append(
                                dict(**common, method=method, **summary, **stats),
                            )
                        for method in ("spacing", "alternating260"):
                            count, delta = paired(
                                streams[method],
                                streams["raw"],
                                ref,
                                onset,
                                cfg,
                            )
                            d = contrasts.setdefault(
                                (*key, method),
                                dict(counts=[], deltas=[]),
                            )
                            d["counts"].append(count)
                            if delta is not None:
                                d["deltas"].append(delta)
                        if seed == cfg["seed_start"] and key == (
                            10000,
                            60,
                            "nominal",
                            80.1,
                            "clean",
                        ):
                            examples = dict(reference=ref, voltage=v, **streams)
    pairs = []
    for key, d in contrasts.items():
        mean, lo, hi = interval(d["deltas"], cfg)
        pairs.append(
            dict(
                zip(
                    ("fs", "nominal", "initial", "target", "noise", "method"),
                    key,
                    strict=True,
                ),
                eligible=len(d["deltas"]),
                min_common=min(d["counts"]),
                delta_hz=mean,
                lo_hz=lo,
                hi_hz=hi,
            ),
        )
    for name, records in (("blocks.csv", rows), ("pairs.csv", pairs)):
        with (output / name).open("w", encoding="utf8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=records[0])
            writer.writeheader()
            writer.writerows(records)
    (output / "manifest.json").write_text(
        json.dumps(dict(revision=revision, hashes=hashes, protocol=cfg), indent=2),
        encoding="utf8",
    )
    if examples:
        np.savez_compressed(output / "example.npz", **examples)
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure

        fig = Figure(figsize=(9, 4), layout="constrained")
        FigureCanvasAgg(fig)
        ax = fig.subplots()
        t = np.arange(len(examples["reference"])) / 10000
        for name in ("reference", "raw", "spacing", "alternating260", "frozen"):
            ax.plot(t, examples[name], label=name, lw=1.2)
        ax.set(xlim=(0.18, 0.45), xlabel="Tiempo (s)", ylabel="Frecuencia (Hz)")
        ax.legend()
        ax.grid(alpha=0.2)
        fig.savefig(output / "example.png", dpi=150)
        fig.savefig(output / "example.pdf")
        fig = Figure(figsize=(9, 4), layout="constrained")
        FigureCanvasAgg(fig)
        ax = fig.subplots()
        for method in (*cfg["methods"], "frozen"):
            group = [
                r for r in rows if r["method"] == method and r["rmse_hz"] is not None
            ]
            ax.scatter(
                [r["coverage"] for r in group],
                [r["rmse_hz"] for r in group],
                s=5,
                alpha=0.16,
                label=method,
            )
        ax.set(xlabel="Cobertura entregada por ensayo", ylabel="RMSE por ensayo (Hz)")
        ax.grid(alpha=0.2)
        ax.legend()
        fig.savefig(output / "coverage.png", dpi=150)
        fig.savefig(output / "coverage.pdf")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    run(args.output, args.revision)


if __name__ == "__main__":
    main()
