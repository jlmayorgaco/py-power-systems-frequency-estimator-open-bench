"""Reduce complete reference and hybrid P03 campaigns with no pooled controls."""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np
from scripts.prony_prefix275 import validate_pair

from openfreqbench.application.panel_protocol import (
    MODULES,
    checkpoint_id,
    file_sha,
    fingerprint,
)
from openfreqbench.application.panel_signals import BLOCKS, CONDITIONS, PRIMARY
from openfreqbench.io.panel import check_inventory, read_plan, read_record, read_runtime
from openfreqbench.metrics.panel import score

FILTERS = ("ipdft", "tft")
WINDOWS = ("onset", "post", "late")


def load(path):
    return json.loads(path.read_bytes())


def csv_rows(path):
    with path.open(encoding="utf8", newline="") as stream:
        return list(csv.DictReader(stream))


def write_csv(path, data):
    with path.open("x", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(data[0]))
        writer.writeheader()
        writer.writerows(data)


def keys(rows):
    expected = {
        (case, b, m) for case in PRIMARY for b in range(BLOCKS) for m in FILTERS
    }
    keyed = {(r["case"], int(r["block"]), r["method"]): r for r in rows}
    if len(keyed) != len(rows) or set(keyed) != expected:
        raise ValueError("Expected the exact paired filter schedule")
    return keyed


def filter_results(folder, browsers, output):
    manifest = folder / "filters.json"
    data = load(manifest)
    if (
        data["cases"] != list(PRIMARY)
        or data["blocks"] != BLOCKS
        or data["samples"] != 8001
        or data["methods"] != list(FILTERS)
        or data["timings"] != file_sha(folder / "native.csv")
        or data["atol"] != 1e-8
        or data["rtol"] != 1e-10
    ):
        raise ValueError("Changed filter campaign")
    reference = keys(csv_rows(folder / "native.csv"))
    engines = ["python", "native"]
    detail = {key: dict(row) for key, row in reference.items()}
    versions = {}
    for name in browsers:
        browser = load(folder / (name + ".json"))
        if (
            browser["manifest"] != file_sha(manifest)
            or browser["engine"] != name
            or browser["requests"]
            or len(set(browser["modules"])) != 2
        ):
            raise ValueError("Unbound browser results or unexpected network traffic")
        versions[name] = {k: v for k, v in browser.items() if k != "rows"}
        for mode in ("portable", "simd"):
            engine = name + "_" + mode
            engines.append(engine)
            for key, r in keys(browser["rows"]).items():
                for suffix in ("_ms", "_error_hz"):
                    detail[key][engine + suffix] = r[mode + suffix]
    result = {}
    for engine in engines:
        result[engine] = {}
        for method in FILTERS:
            selected = [row for (c, b, m), row in detail.items() if m == method]
            elapsed = np.array([float(r[engine + "_ms"]) for r in selected])
            errors = np.array([float(r[engine + "_error_hz"]) for r in selected])
            if (
                not np.isfinite(elapsed).all()
                or elapsed.min() < 0
                or not np.isfinite(errors).all()
                or errors.min() < 0
                or errors.max() > data["atol"]
            ):
                raise ValueError("Invalid filter timing or excessive absolute error")
            result[engine][method] = {
                "calls": len(selected),
                "sum_s": float(elapsed.sum() / 1000),
                "median_ms": float(np.median(elapsed)),
                "max_hz": float(errors.max()),
            }
    write_csv(output / "filters.csv", list(detail.values()))
    return {
        "timings": result,
        "browsers": versions,
        "source": {k: v for k, v in data.items() if k != "files"},
    }, reference


def check_times(rows, summary, digest):
    """Support original #275 reports while detecting an exchanged timing file."""
    pids = set()
    blocks = {}
    for row in rows:
        pid = int(row["pid"])
        block = row["name"].rsplit("-", 1)[1]
        if pid < 1 or pid != blocks.setdefault(block, pid):
            raise ValueError("A grouped block must run on one process")
        pids.add(pid)
    if (
        len(pids) != summary["workers"]
        or summary.get("timings_sha256", digest) != digest
    ):
        raise ValueError("Timing fingerprint or worker count mismatch")
    for field, total in (
        ("seconds", "worker_s"),
        ("prediction_prony", "prony_worker_s"),
    ):
        values = [float(r[field]) for r in rows]
        if not all(math.isfinite(v) and v > 0 for v in values) or not math.isclose(
            math.fsum(values),
            summary[total],
            rel_tol=1e-10,
        ):
            raise ValueError(f"Timing sum mismatch for {field}")


def campaign(folder):
    root = folder / "campaign"
    check_inventory(root)
    profile = fingerprint(read_plan(root))
    runtime = read_runtime(root)
    summary = load(folder / "summary.json")
    rows = csv_rows(folder / "timings.csv")
    timing = {r["name"]: r for r in rows}
    all_names = {f"{c}-{b:02}.npz" for c in CONDITIONS for b in range(BLOCKS)}
    if (
        set(timing) != all_names
        or len(timing) != len(rows)
        or summary["mode"] != "full"
        or summary["records"] != len(rows)
        or summary["protocol"] != profile
        or summary["runtime"] != runtime
        or not math.isfinite(summary["pool_wall_s"])
        or summary["pool_wall_s"] <= 0
    ):
        raise ValueError("Incorrect timing schedule or campaign identity")
    digest = file_sha(folder / "timings.csv")
    check_times(rows, summary, digest)
    summary["audited_timings_sha256"] = digest
    return root, profile, runtime, summary, timing


def timing_value(row, method):
    value = float(row["prediction_" + method])
    if not math.isfinite(value) or value <= 0:
        raise ValueError("Invalid per-method time")
    return value


def compare(reference, hybrid, filters, browsers, output):
    a, b = campaign(reference), campaign(hybrid)
    left, right = a[3], b[3]
    output.mkdir(exist_ok=False, parents=True)
    bench, kernels = filter_results(filters, browsers, output)
    backend = b[2].copy()
    plug = backend.pop("optional_backend", {})
    if (
        plug.get("name") != "paired-filters-233-v1"
        or plug.get("library_sha256") != bench["source"]["library"]
        or a[2] != backend
        or "optional_backend" in a[2]
        or a[1] != b[1]
        or left["workers"] != right["workers"]
        or left["baseline_sha256"] != right["baseline_sha256"]
        or left["baseline_sha256"] != bench["source"]["baseline"]
    ):
        raise ValueError("Runs are not paired to the same implementation and baseline")
    provenance = [{}, {}]
    ids = [checkpoint_id(r[1], r[2]) for r in (a, b)]
    seen = set()
    excluded = []
    samples = 0
    audits = []
    scores = []
    signals = {}
    for i, case in enumerate(CONDITIONS):
        for block in range(BLOCKS):
            key = f"{case}-{block:02}"
            r, s = (
                read_record(run[0], case, block, ident)
                for run, ident in zip((a, b), ids, strict=True)
            )
            for j, row in enumerate((r, s)):
                provenance[j][key] = row.trace_sha256
            validate_pair(r, s)
            if case not in PRIMARY:
                excluded.extend(
                    [
                        {"name": key, "method": m, "error": failure}
                        for m, failure in zip(MODULES, r.failures, strict=True)
                        if failure
                    ],
                )
                continue
            if any(r.failures) or r.input_sha256 in seen or len(r.time) != 8001:
                raise ValueError(
                    f"Unavailable method, duplicate or malformed signal in {key}",
                )
            seen.add(r.input_sha256)
            for method in FILTERS:
                if kernels[case, block, method]["sha256"] != r.input_sha256:
                    raise ValueError("Different input in the browser kernel replay")
            mask = np.isfinite(r.predictions)
            samples += int(mask.sum())
            deltas = np.max(
                np.where(mask, np.abs(r.predictions - s.predictions), 0),
                axis=1,
            )
            m1 = score(r.predictions, r.reference)
            m2 = score(s.predictions, s.reference)
            for window in WINDOWS:
                if (
                    not np.isfinite(m1[window]).all()
                    or not np.isfinite(m2[window]).all()
                ):
                    raise ValueError(
                        f"Incomplete paired window {case} {block} {window}",
                    )
            signals[key] = r.input_sha256
            for j, name in enumerate(MODULES):
                rec = {
                    "case": case,
                    "block": block,
                    "method": name,
                    "valid": int(mask[j].sum()),
                    "max_abs_hz": float(deltas[j]),
                    "reference_s": timing_value(a[4][key + ".npz"], name),
                    "hybrid_s": timing_value(b[4][key + ".npz"], name),
                }
                for win in WINDOWS:
                    rec[win + "_reference_mhz"] = m1[win][j]
                    rec[win + "_hybrid_mhz"] = m2[win][j]
                scores.append(rec)
        print(f"Verified {i+1} conditions", flush=True)
    for run, hashes in zip((a, b), provenance, strict=True):
        if fingerprint([run[1], run[2], hashes]) != run[3]["result_sha256"]:
            raise ValueError("Trace set changed since timing")
    for name in MODULES:
        rows = [r for r in scores if r["method"] == name]
        sums = [sum(r[k + "_s"] for r in rows) for k in ("reference", "hybrid")]
        rec = {
            "method": name,
            "records": len(rows),
            "valid": sum(r["valid"] for r in rows),
            "reference_s": sums[0],
            "hybrid_s": sums[1],
            "max_abs_hz": max(r["max_abs_hz"] for r in rows),
        }
        for w in WINDOWS:
            rec[w + "_mhz"] = float(np.mean([r[w + "_hybrid_mhz"] for r in rows]))
            rec[w + "_max_delta_mhz"] = max(
                abs(r[w + "_reference_mhz"] - r[w + "_hybrid_mhz"]) for r in rows
            )
        audits.append(rec)
    write_csv(output / "methods.csv", audits)
    write_csv(output / "scores.csv", scores)
    selected = [
        {k: v for k, v in run[3].items() if k not in ("setup_and_inventory_s",)}
        for run in (a, b)
    ]
    result = dict(
        protocol="233-paired-v1",
        campaigns=selected,
        primary_records=len(seen),
        primary_evaluations=len(scores),
        finite_samples=samples,
        compared_samples=len(scores) * 8001,
        matched_mask=True,
        control_failures=excluded,
        signals_sha256=fingerprint(signals),
        methods=audits,
        filters=bench,
        files={p.name: file_sha(p) for p in output.glob("*.csv")},
    )
    (output / "summary.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n",
        encoding="utf8",
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("reference", "hybrid", "filters", "output"):
        parser.add_argument("--" + flag, type=Path, required=True)
    parser.add_argument(
        "--browsers",
        nargs="+",
        choices=("chromium", "firefox"),
        default=["chromium", "firefox"],
    )
    compare(**vars(parser.parse_args()))
