"""Independently audit the Kalman calibration study and its reductions."""

from __future__ import annotations

import argparse
import csv
import hashlib
from itertools import combinations
import json
from pathlib import Path

import numpy as np

METHODS = ("UKF", "CKF", "EKF_Freq")
ARMS = ("default", "rms", "tuned_legacy", "tuned_rms")
CONTRASTS = (
    ("rms", "default"),
    ("tuned_legacy", "default"),
    ("tuned_rms", "default"),
    ("tuned_rms", "tuned_legacy"),
)
CONDITIONS = tuple(
    (n, s, z) for n in (50, 60) for s in (-4, 0, 4) for z in ("clean", "snr40")
)
GRID = tuple((q, r) for q in (0.05, 0.25, 1.0) for r in (0.01, 0.1))
REPO = Path(__file__).resolve().parents[1]
PROTOCOL_SHA256 = "c0b6f819b07ab588eff5e8cc34b596b0b09bd52a69c864e15d1a6c928b6a200b"
FS = 10000
N = 5000
POST = slice(2000, N)
PRE = slice(1000, 2000)


def digest(values):
    return hashlib.sha256(np.asarray(values, dtype="<f8").tobytes()).hexdigest()


def metrics(y, amp, ref, peak):
    """Reduce recorded outputs using the registered sample-index windows."""
    valid = np.isfinite(y)
    first = int(np.flatnonzero(valid)[0]) if valid.any() else None
    post = valid[POST] & np.isfinite(ref[POST])
    count = int(post.sum())
    err = y[POST] - ref[POST]
    good = post & (np.abs(err) <= 0.1)
    runs = np.convolve(good.astype(int), np.ones(200, dtype=int), mode="valid")
    hits = np.flatnonzero(runs == 200)
    av = amp[PRE]
    pre_err = (y - ref)[PRE]
    pre_err = pre_err[np.isfinite(pre_err)]
    amp_ok = np.isfinite(av).all()
    return dict(
        first=first,
        valid=count,
        coverage=count / 3000,
        rmse_hz=float(np.sqrt(np.mean(err[post] ** 2))) if count else None,
        peak_hz=float(np.max(np.abs(err[post]))) if count else None,
        settling_ms=float(hits[0] * 1000 / FS) if len(hits) else None,
        amp_bias_pu=float(np.mean(av) - peak) if amp_ok else None,
        amp_ripple_pu=float(np.std(av)) if amp_ok else None,
        frequency_ripple_hz=float(np.std(pre_err)) if len(pre_err) else None,
    )


def compare_number(value, expected, label):
    actual = None if value == "" else float(value)
    if expected is None:
        if actual is not None:
            raise ValueError(f"{label}: expected missing, got {actual}")
    elif (
        actual is None
        or not np.isfinite(actual)
        or not np.isclose(actual, expected, rtol=1e-8, atol=1e-9)
    ):
        raise ValueError(f"{label}: expected {expected}, got {actual}")


def signal(nominal, slope, noise, seed):
    rng = np.random.default_rng(seed)
    phase = rng.uniform(-np.pi, np.pi)
    peak = rng.uniform(0.65, 1.25)
    z = rng.standard_normal(N)
    t = np.arange(N) / FS
    u = np.maximum(t - 0.2, 0)
    ref = nominal - 0.5 + slope * u
    v = peak * np.sin(phase + 2 * np.pi * ((nominal - 0.5) * t + 0.5 * slope * u**2))
    if noise == "snr40":
        v += peak / np.sqrt(2) / 100 * z
    elif noise != "clean":
        raise ValueError("Unknown noise")
    return v, ref, peak


def loss(y, ref):
    e = y[POST] - ref[POST]
    valid = np.isfinite(e)
    return float(np.sqrt((np.sum(e[valid] ** 2) + 40**2 * (~valid).sum()) / 3000))


def paired_delta(a, b, ref):
    common = np.isfinite(a[POST]) & np.isfinite(b[POST]) & np.isfinite(ref[POST])
    if common.sum() < 2850:
        return None
    return float(
        np.sqrt(np.mean((a[POST][common] - ref[POST][common]) ** 2))
        - np.sqrt(np.mean((b[POST][common] - ref[POST][common]) ** 2)),
    )


def interval(values):
    if len(values) < 57:
        return None, None, None
    x = np.asarray(values)
    indices = np.random.default_rng(512999).integers(0, len(x), size=(2000, len(x)))
    lo, hi = np.percentile(x[indices].mean(axis=1), [2.5, 97.5])
    return float(x.mean()), float(lo), float(hi)


def read_csv(path):
    with path.open(encoding="utf8", newline="") as f:
        return list(csv.DictReader(f))


def row_key(row):
    return (
        int(row["nominal"]),
        int(row["slope"]),
        row["noise"],
        int(row["seed"]),
        row["method"],
        row["arm"],
        float(row["q"]),
        float(row["r"]),
    )


def unique_rows(rows):
    indexed = {row_key(r): r for r in rows}
    if len(indexed) != len(rows):
        raise ValueError("Duplicate study rows")
    return indexed


def amplitude_history(v, nominal, rms):
    """Compute the amplitude consumed at each sample using only prior inputs."""
    a = np.ones(N)
    if rms:
        length = round(FS / nominal)
        windows = np.lib.stride_tricks.sliding_window_view(v, length)
        a[length:] = np.maximum(0.001, np.sqrt(2 * np.mean(windows[:-1] ** 2, axis=1)))
    else:
        for i in range(1, N):
            a[i] = max(0.001, a[i - 1] + 0.01 * (abs(v[i - 1]) * np.sqrt(2) - a[i - 1]))
    return a


def check_summary(row, m, expected_status, expected_loss, label):
    if row["status"] != expected_status:
        raise ValueError(f'{label}: status {row["status"]} != {expected_status}')
    for field, value in m.items():
        compare_number(row[field], value, f"{label} {field}")
    compare_number(row["loss_hz"], expected_loss, f"{label} loss_hz")


def audit(root):
    manifests = [
        json.loads((root / f"{stage}.json").read_text(encoding="utf8"))
        for stage in ("calibration", "validation")
    ]
    for manifest, filename, blocks in zip(
        manifests,
        ("calibration.csv", "results.csv"),
        (96, 720),
        strict=True,
    ):
        if (
            manifest["digest"]
            != hashlib.sha256((root / filename).read_bytes()).hexdigest()
            or manifest["blocks"] != blocks
        ):
            raise ValueError(f"{filename}: manifest mismatch")
    if manifests[0]["identity"] != manifests[1]["identity"]:
        raise ValueError("Calibration and validation implementation identities differ")
    identity = manifests[0]["identity"]
    protocol = REPO / "docs/next/protocols/kalman212.json"

    def text_hash(p):
        return hashlib.sha256(p.read_text(encoding="utf8").encode()).hexdigest()

    if (
        identity["protocol"] != PROTOCOL_SHA256
        or text_hash(protocol) != PROTOCOL_SHA256
    ):
        raise ValueError("Protocol identity mismatch")
    base = REPO / "src/openfreqbench/estimators"
    files = [
        base / "registry.py",
        base / "common/base.py",
        REPO / "scripts/kalman212.py",
        *(
            base / "monophasic/f1_kalman" / name
            for name in ("ckf.py", "ukf.py", "ekf_freq.py", "_sigma.py")
        ),
    ]
    if identity["sources"] != {p.name: text_hash(p) for p in files}:
        raise ValueError("Study source identity mismatch")
    calibration = unique_rows(read_csv(root / "calibration.csv"))
    results = unique_rows(read_csv(root / "results.csv"))
    expected_cal = {
        (*c[:2], c[2], seed, method, "rms", q, r)
        for c in CONDITIONS
        for seed in range(512100, 512108)
        for method in METHODS
        for q, r in GRID
    }
    if set(calibration) != expected_cal:
        raise ValueError("Calibration grid differs from protocol")
    selected = json.loads((root / "selected.json").read_text(encoding="utf8"))
    if set(selected) != set(METHODS):
        raise ValueError("Selection methods differ from protocol")
    scores = {method: {pair: [] for pair in GRID} for method in METHODS}
    hashes = {}
    cal_amp = {}
    for key, row in calibration.items():
        n, s, noise, seed, method, arm, q, r = key
        block = (n, s, noise, seed)
        if block not in hashes:
            v, _, peak = signal(*block)
            hashes[block] = digest(v)
            a = amplitude_history(v, n, True)[PRE]
            cal_amp[block] = (float(np.mean(a) - peak), float(np.std(a)))
        if row["sha256"] != hashes[block]:
            raise ValueError(f"Calibration input digest: {key}")
        count = int(row["valid"])
        if not 0 <= count <= 3000:
            raise ValueError(f"Calibration count: {key}")
        first = int(row["first"]) if row["first"] else None
        if first is not None and not 333 <= first < N:
            raise ValueError(f"Calibration first: {key}")
        if count and (first is None or first >= N - count + 1):
            raise ValueError(f"Calibration first/count: {key}")
        for field, value in zip(
            ("amp_bias_pu", "amp_ripple_pu"),
            cal_amp[block],
            strict=True,
        ):
            compare_number(row[field], value, f"{key} {field}")
        for field in ("peak_hz", "settling_ms", "frequency_ripple_hz"):
            if row[field] and (
                not np.isfinite(float(row[field])) or float(row[field]) < 0
            ):
                raise ValueError(f"Calibration {field}: {key}")
        compare_number(row["coverage"], count / 3000, f"{key} coverage")
        if row["status"] not in ("ok", "invalid", "error") or (
            row["status"] != "error"
            and row["status"] != ("ok" if count >= 2850 else "invalid")
        ):
            raise ValueError(f"Calibration status: {key}")
        if "failure" in row and bool(row["failure"]) != (row["status"] == "error"):
            raise ValueError(f"Calibration failure flag: {key}")
        rmse = float(row["rmse_hz"]) if row["rmse_hz"] else None
        if (count == 0) != (rmse is None) or (
            rmse is not None and (not np.isfinite(rmse) or rmse < 0)
        ):
            raise ValueError(f"Calibration RMSE: {key}")
        expected_loss = np.sqrt(
            ((rmse or 0) ** 2 * count + 1600 * (3000 - count)) / 3000,
        )
        compare_number(row["loss_hz"], expected_loss, f"{key} loss")
        scores[method][(q, r)].append(float(expected_loss))
    chosen = {}
    for method in METHODS:
        chosen[method] = min(GRID, key=lambda p: (np.mean(scores[method][p]), *p))
        if (float(selected[method]["q"]), float(selected[method]["r"])) != chosen[
            method
        ]:
            raise ValueError(f"Wrong selected parameters: {method}")
    expected_test = {
        (
            *c[:2],
            c[2],
            seed,
            method,
            arm,
            *(chosen[method] if arm.startswith("tuned") else (1.0, 0.01)),
        )
        for c in CONDITIONS
        for seed in range(512600, 512660)
        for method in METHODS
        for arm in ARMS
    }
    if set(results) != expected_test:
        raise ValueError("Validation grid differs from protocol")
    pair_values = {
        (c, m, a, b): [] for c in CONDITIONS for m in METHODS for a, b in CONTRASTS
    }
    cross_values = {
        (c, m, arm, base): []
        for c in CONDITIONS
        for m, base in combinations(METHODS, 2)
        for arm in ARMS
    }
    for n, s, noise in CONDITIONS:
        for seed in range(512600, 512660):
            block = (n, s, noise, seed)
            v, ref, peak = signal(*block)
            path = root / "traces" / f"{n}_{s}_{noise}_{seed}.npz"
            with np.load(path, allow_pickle=False) as data:
                for name, expected in (("voltage", v), ("reference", ref)):
                    actual = data[name]
                    if actual.shape != (N,) or not np.array_equal(actual, expected):
                        raise ValueError(f"{path.name}: {name}")
                ys, amps, errors = data["frequency"], data["amplitude"], data["errors"]
            if (
                ys.shape != (3, 4, N)
                or amps.shape != ys.shape
                or errors.shape != (3, 4)
                or errors.dtype != bool
            ):
                raise ValueError(f"{path.name}: trace shape or error flags")
            if np.isinf(ys).any() or np.isinf(amps).any():
                raise ValueError(f"{path.name}: infinite trace")
            histories = [amplitude_history(v, n, False), amplitude_history(v, n, True)]
            for i, method in enumerate(METHODS):
                if chosen[method] == (1.0, 0.01):
                    for a, b in ((0, 2), (1, 3)):
                        if (
                            not np.array_equal(ys[i, a], ys[i, b], equal_nan=True)
                            or errors[i, a] != errors[i, b]
                        ):
                            raise ValueError(
                                f"{path.name}: inconsistent identical configurations",
                            )
                for j, arm in enumerate(ARMS):
                    y, amp = ys[i, j], amps[i, j]
                    observed = np.isfinite(amp)
                    if (not errors[i, j] and not observed.all()) or not np.allclose(
                        amp[observed],
                        histories[j in (1, 3)][observed],
                        rtol=0,
                        atol=2e-12,
                    ):
                        raise ValueError(
                            f"{path.name}: noncausal or incorrect amplitude {method} {arm}",
                        )
                    valid = np.isfinite(y)
                    if valid[:333].any() or np.any((y[valid] < 40) | (y[valid] > 80)):
                        raise ValueError(f"{path.name}: invalid frequency guard")
                    m = metrics(y, amp, ref, peak)
                    state = (
                        "error"
                        if errors[i, j]
                        else ("ok" if m["valid"] >= 2850 else "invalid")
                    )
                    q, r = chosen[method] if arm.startswith("tuned") else (1.0, 0.01)
                    row = results[(*block, method, arm, q, r)]
                    if "failure" in row and bool(row["failure"]) != bool(errors[i, j]):
                        raise ValueError(f"{path.name}: failure flag mismatch")
                    if row["sha256"] != digest(v):
                        raise ValueError(f"{path.name}: validation input digest")
                    check_summary(
                        row,
                        m,
                        state,
                        loss(y, ref),
                        f"{path.name} {method} {arm}",
                    )
                for a, b in CONTRASTS:
                    if (
                        not errors[i, ARMS.index(a)]
                        and not errors[i, ARMS.index(b)]
                        and np.isfinite(ys[i, ARMS.index(a), POST]).sum() >= 2850
                        and np.isfinite(ys[i, ARMS.index(b), POST]).sum() >= 2850
                    ):
                        d = paired_delta(
                            ys[i, ARMS.index(a)],
                            ys[i, ARMS.index(b)],
                            ref,
                        )
                        if d is not None:
                            pair_values[((n, s, noise), method, a, b)].append(d)
            for m, base in combinations(range(len(METHODS)), 2):
                for j, arm in enumerate(ARMS):
                    if errors[m, j] or errors[base, j]:
                        continue
                    a, b = ys[m, j], ys[base, j]
                    if (
                        np.isfinite(a[POST]).sum() < 2850
                        or np.isfinite(b[POST]).sum() < 2850
                    ):
                        continue
                    d = paired_delta(a, b, ref)
                    if d is not None:
                        cross_values[
                            ((n, s, noise), METHODS[m], arm, METHODS[base])
                        ].append(d)
    check_pairs(root, pair_values)
    check_pairs(root, cross_values, filename="exploratory_methods.csv")
    check_summaries(root, results, chosen)
    return dict(
        study="kalman212-v1",
        calibration_rows=len(calibration),
        validation_rows=len(results),
        paired_comparisons=len(pair_values),
        selected={m: dict(q=chosen[m][0], r=chosen[m][1]) for m in METHODS},
        status="passed",
    )


def check_pairs(root, values, filename="pairs.csv"):
    rows = read_csv(root / filename)
    indexed = {}
    for row in rows:
        key = (
            ((int(row["nominal"]), int(row["slope"]), row["noise"])),
            row["method"],
            row["arm"],
            row["baseline"],
        )
        if key in indexed:
            raise ValueError(f"Duplicate pair: {key}")
        indexed[key] = row
    if set(indexed) != set(values):
        raise ValueError("Paired comparison grid differs from protocol")
    for key, ds in values.items():
        row = indexed[key]
        compare_number(row["eligible"], len(ds), f"{key} eligible")
        for field, value in zip(
            ("delta_hz", "lo_hz", "hi_hz"),
            interval(ds),
            strict=True,
        ):
            compare_number(row[field], value, f"{key} {field}")


def check_summaries(root, results, chosen):
    indexed = {}
    for row in read_csv(root / "summary.csv"):
        key = (
            (int(row["nominal"]), int(row["slope"]), row["noise"]),
            row["method"],
            row["arm"],
        )
        if key in indexed:
            raise ValueError(f"Duplicate summary: {key}")
        indexed[key] = row
    expected = {(c, m, a) for c in CONDITIONS for m in METHODS for a in ARMS}
    if set(indexed) != expected:
        raise ValueError("Summary grid differs from protocol")
    for (c, m, a), row in indexed.items():
        q, r = chosen[m] if a.startswith("tuned") else (1.0, 0.01)
        records = [results[(*c, seed, m, a, q, r)] for seed in range(512600, 512660)]
        eligible = [v for v in records if v["status"] == "ok"]

        def statistic(field, fn=np.mean, eligible=eligible):
            vals = [float(v[field]) for v in eligible if v[field] != ""]
            return float(fn(vals)) if vals else None

        values = dict(
            blocks=len(records),
            eligible=len(eligible),
            coverage=float(np.mean([float(v["coverage"]) for v in records])),
            rmse_hz=statistic("rmse_hz"),
            peak_hz=statistic("peak_hz", np.max),
            settled=sum(v["settling_ms"] != "" for v in eligible),
            settling_ms=statistic("settling_ms", np.median),
            amp_bias_pu=statistic("amp_bias_pu"),
            amp_ripple_pu=statistic("amp_ripple_pu"),
            frequency_ripple_hz=statistic("frequency_ripple_hz"),
        )
        for field, value in values.items():
            compare_number(row[field], value, f"{c} {m} {a} summary {field}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = audit(args.study)
    args.output.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n",
        encoding="utf8",
    )


if __name__ == "__main__":
    main()
