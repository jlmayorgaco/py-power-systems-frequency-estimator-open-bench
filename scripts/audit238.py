"""Independent numerical audit of frozen qualification traces and CSV reductions."""

from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path

import numpy as np

ROOT = Path("artifacts/program")
PROFILE = json.loads(Path("docs/next/protocols/catalog238.json").read_text())
WINDOWS = {
    "pre": (2800, 3000),
    "onset": (3001, 3201),
    "early": (3201, 4001),
    "middle": (4001, 6001),
    "late": (6001, 8001),
    "post": (3001, 8001),
}
LIMITS = {"short": 200, "long": 800}
METHODS = [*sorted(PROFILE["methods"]), "TKEOBackwardV1", "ZeroCrossing.measured-v1"]


def tkeo(v):
    out = np.full(len(v), np.nan)
    h, ready = 60.0, False
    for i in range(3, len(v)):
        a, b, c, x = map(float, v[i - 3 : i + 1])
        px = c * c - b * x
        py = (c - b) ** 2 - (b - a) * (x - c)
        if abs(px) > 1e-10 and py >= 0:
            arg = 1 - py / (2 * px)
            if -1 <= arg <= 1:
                f = np.arccos(arg) / (2 * np.pi / 10000)
                if 10 <= f <= 120:
                    h = 0.99 * h + 0.01 * f
                    ready = True
        if ready:
            out[i] = h
    return out


def zc(v, measured):
    out = np.full(len(v), np.nan)
    prev = 0.0
    last = None
    fresh = False
    freq = 60.0
    buf = []
    for i, x in enumerate(v):
        buf.append(float(x))
        if len(buf) > 5:
            buf.pop(0)
        if len(buf) < 5:
            continue
        curr = sum(buf) / len(buf)
        if (curr >= 0) != (prev >= 0) and i > 4:
            den = abs(prev) + abs(curr)
            cross = i - 1 + (abs(prev) / den if den > 1e-9 else 0.5)
            if last is not None and cross - last > 1e-9:
                candidate = 10000 / (2 * (cross - last))
                if 40 < candidate < 80:
                    freq = candidate
                    fresh = True
            last = cross
        prev = curr
        valid = (
            fresh
            if measured
            else last is not None
            and i - 3 > int(2 + 10000 / (4 * 60))
            and 40 <= freq <= 80
        )
        if valid:
            out[i] = freq
    return out


def close(a, b):
    return np.allclose(a, b, rtol=1e-9, atol=1e-10, equal_nan=True)


def main():
    blockfile = ROOT / "reduced238-v2/blocks.csv"
    cellfile = ROOT / "reduced238-v2/cells.csv"
    errors = []
    counts = Counter()
    groups = defaultdict(list)
    with blockfile.open(newline="", encoding="utf8") as f:
        rows = csv.DictReader(f)
        for path in sorted((ROOT / "qualify238/traces").glob("*.npz")):
            if (
                hashlib.sha256(path.read_bytes()).hexdigest()
                != path.with_suffix(".sha256").read_text().strip()
            ):
                errors.append("checksum " + path.name)
            with np.load(path, allow_pickle=False) as d:
                name = str(d["scenario"])
                block = int(d["block"])
                v, t, r, y = (d[k] for k in ("voltage", "time", "reference", "hz"))
                meta = json.loads(str(d["methods"]))
                if not close(np.diff(t), np.full(len(t) - 1, 0.0001)):
                    errors.append("clock " + name)
                for method, independently in (
                    ("TKEOBackwardV1", lambda v=v: tkeo(v)),
                    ("ZeroCrossing", lambda v=v: zc(v, False)),
                    ("ZeroCrossing.measured-v1", lambda v=v: zc(v, True)),
                ):
                    j = METHODS.index(method)
                    if meta[j]["status"] == "ok":
                        expected = independently()
                        if not close(expected, y[j]):
                            errors.append("estimator " + path.name + " " + method)
                        counts["estimator_replays"] += 1
                anchor = y[METHODS.index("ZeroCrossing")]
                for j, method in enumerate(METHODS):
                    for window, (lo, hi) in WINDOWS.items():
                        for budget, lim in LIMITS.items():
                            row = next(rows)
                            key = (name, block, method, window, budget)
                            got = tuple(
                                row[k]
                                for k in (
                                    "scenario",
                                    "block",
                                    "method",
                                    "window",
                                    "budget",
                                )
                            )
                            if got != (name, str(block), method, window, budget):
                                errors.append("row order " + str(key))
                            status = meta[j]["status"]
                            latency = meta[j]["latency"]
                            frac = delta = None
                            failed = status.startswith("failed:") or status in (
                                "no valid estimates",
                                "contract error",
                                "execution error",
                            )
                            attempted = failed or status in ("negative-control", "ok")
                            if status == "ok":
                                if latency is None or latency > lim:
                                    status = "latency-withheld"
                                elif (
                                    meta[METHODS.index("ZeroCrossing")]["status"]
                                    != "ok"
                                ):
                                    status = "anchor-unavailable"
                                else:
                                    a, b, ref = y[j, lo:hi], anchor[lo:hi], r[lo:hi]
                                    mask = (
                                        np.isfinite(a)
                                        & np.isfinite(b)
                                        & np.isfinite(ref)
                                    )
                                    frac = float(mask.sum() / (hi - lo))
                                    if frac < 0.95:
                                        status = "coverage-withheld"
                                    else:
                                        delta = float(
                                            np.linalg.norm(a[mask] - ref[mask])
                                            / np.sqrt(mask.sum())
                                            - np.linalg.norm(b[mask] - ref[mask])
                                            / np.sqrt(mask.sum()),
                                        )
                            if (
                                row["status"] != status
                                or (frac is None) != (row["common_fraction"] == "")
                                or (delta is None) != (row["delta_hz"] == "")
                            ):
                                errors.append("status " + str(key))
                            elif frac is not None and not close(
                                frac,
                                float(row["common_fraction"]),
                            ):
                                errors.append("coverage " + str(key))
                            elif delta is not None and not close(
                                delta,
                                float(row["delta_hz"]),
                            ):
                                errors.append("delta " + str(key))
                            groups[(name, method, window, budget)].append(
                                (attempted, failed, delta),
                            )
                            counts["block_rows"] += 1
        if next(rows, None) is not None:
            errors.append("extra block rows")
    with cellfile.open(newline="", encoding="utf8") as f:
        for row in csv.DictReader(f):
            name, method, window, budget = (
                row[k] for k in ("scenario", "method", "window", "budget")
            )
            c = PROFILE["scenarios"][name]
            unsupported = (
                method == "PI_GRU"
                or c["reference_kind"] != "analytic"
                or (method == "TKEOBackwardV1" and c["nominal"] != 60)
                or PROFILE["methods"]
                .get(method, {})
                .get("spec", {})
                .get("is_three_phase", False)
            )
            planned = (
                0
                if name == "G4_E18_Chamorro_Event" or unsupported
                else 60 if c["stochastic"] else 1
            )
            # Playback has no trace and therefore no planned blocks.
            g = groups.get((name, method, window, budget), [])
            vals = [d for _, _, d in g if d is not None]
            failed = sum(f for _, f, _ in g)
            eligible = planned > 0 and len(vals) / planned >= 0.95
            expected = {
                "planned": planned,
                "attempted": sum(a for a, _, _ in g),
                "failed": failed,
                "eligible_blocks": len(vals),
                "withheld": planned - len(vals) - failed,
                "published": int(eligible),
            }
            if any(int(row[k]) != v for k, v in expected.items()):
                errors.append("cell counts " + str((name, method, window, budget)))
            if eligible:
                x = np.array(vals)
                stats = {
                    "mean": x.mean(),
                    "p95_abs": np.percentile(abs(x), 95),
                    "max_abs": abs(x).max(),
                    "reversal": int(x.min() < 0 < x.max()),
                }
                if len(x) > 1:
                    stats["mcse"] = x.std(ddof=1) / np.sqrt(len(x))
                elif row["mcse"] != "":
                    errors.append("unexpected mcse")
                if any(not close(v, float(row[k])) for k, v in stats.items()):
                    errors.append("cell stats " + str((name, method, window, budget)))
            elif any(
                row[k] != "" for k in ("mean", "mcse", "p95_abs", "max_abs", "reversal")
            ):
                errors.append("unpublished stats")
            counts["cell_rows"] += 1
    result = {
        "counts": dict(counts),
        "error_count": len(errors),
        "first_errors": errors[:30],
        "scope": "Independent block/cell numerical reduction and three estimator replays",
    }
    (ROOT / "audit238.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    print(json.dumps(result, indent=2))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
