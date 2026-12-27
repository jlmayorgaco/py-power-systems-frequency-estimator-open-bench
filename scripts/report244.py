"""Check and summarize paired #233 / #244 replays without mixing controls."""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np
from scripts.prony_prefix275 import validate_pair
from scripts.report233 import WINDOWS, campaign, load, timing_value, write_csv
from scripts.subspace244 import REASONS, SIZES
from scripts.subspace_backend244 import validate_failures

from openfreqbench.application.panel_protocol import (
    MODULES,
    checkpoint_id,
    file_sha,
    fingerprint,
)
from openfreqbench.application.panel_signals import BLOCKS, CONDITIONS, PRIMARY
from openfreqbench.io.panel import read_record
from openfreqbench.metrics.panel import score


def paired(left, right):
    old = left["runtime"]
    runtime = right["runtime"].copy()
    active = runtime.pop("optional_backend", {})
    runtime["optional_backend"] = active.get("kernels")
    if (
        active.get("name") != "guarded-subspace-244-v1"
        or active.get("reasons") != list(REASONS)
        or runtime != old
        or old.get("optional_backend", {}).get("name") != "paired-filters-233-v1"
        or left["workers"] != right["workers"]
        or left["baseline_sha256"] != right["baseline_sha256"]
        or left["protocol"] != right["protocol"]
        or left["historical_failures"] != 2
        or right["historical_failures"] != 2
        or any(
            r.get("timings_sha256") != r["audited_timings_sha256"]
            for r in (left, right)
        )
    ):
        raise ValueError("Campaigns do not isolate the #244 backend")


def updates(root, summary, reasons=REASONS):
    files = summary["update_files"]
    if set(files) != {str(b) for b in range(BLOCKS)}:
        raise ValueError("Incomplete update manifest")
    rows = []
    for b in range(BLOCKS):
        p = root / f"updates-{b:02}.json"
        if file_sha(p) != files[str(b)]:
            raise ValueError("Update log changed")
        data = load(p)
        if set(data) != set(CONDITIONS):
            raise ValueError("Missing update record")
        for case, detail in data.items():
            validate_failures(case, b, detail["failures"])
            counts = detail["counts"]
            if set(counts) != set(SIZES):
                raise ValueError("Missing method counts")
            for method, v in counts.items():
                if (
                    len(v) != len(reasons)
                    or any(type(c) is not int or c < 0 for c in v)
                    or not 0 < sum(v) <= 801
                ):
                    raise ValueError("Invalid solve counts")
                extra = {}
                if reasons != REASONS:
                    attempts = detail["native_counts"][method]
                    if type(attempts) is not int or not sum(v) <= attempts <= 1602:
                        raise ValueError("Invalid speculative work count")
                    if case in PRIMARY and (any(v[2:]) or attempts != sum(v)):
                        raise ValueError("Historical recheck in the primary panel")
                    extra["native_attempts"] = attempts
                rows.append(
                    dict(
                        **extra,
                        case=case,
                        block=b,
                        method=method,
                        **dict(zip(reasons, v, strict=True)),
                    ),
                )
    return rows


def summarize(scores, method):
    rows = [r for r in scores if r["method"] == method]
    if len(rows) != len(PRIMARY) * BLOCKS:
        raise ValueError("Incomplete method")
    record = dict(method=method, records=len(rows), valid=sum(r["valid"] for r in rows))
    for kind in ("reference", "optimized"):
        record[kind + "_s"] = sum(r[kind + "_s"] for r in rows)
    record["factor"] = record["reference_s"] / record["optimized_s"]
    record["mean_record_signed_delta_hz"] = float(
        np.mean([r["mean_signed_delta_hz"] for r in rows]),
    )
    record["max_abs_hz"] = max(r["max_abs_hz"] for r in rows)
    record["p99_record_max_hz"] = float(
        np.quantile([r["max_abs_hz"] for r in rows], 0.99),
    )
    record["max_tolerance_fraction"] = max(r["max_tolerance_fraction"] for r in rows)
    for w in WINDOWS:
        a = np.asarray([r[w + "_reference_mhz"] for r in rows])
        b = np.asarray([r[w + "_optimized_mhz"] for r in rows])
        record[w + "_mhz"] = float(b.mean())
        record[w + "_max_delta_mhz"] = float(np.max(np.abs(a - b)))
    return record


def compare(reference, optimized, output, *, portable=False):
    a, b = campaign(reference), campaign(optimized)
    if portable:
        from scripts.report339 import check_portable
        from scripts.subspace337 import REASONS as reasons

        check_portable(a[3], b[3])
    else:
        paired(a[3], b[3])
        reasons = REASONS
    counts = updates(optimized, b[3], reasons)
    ids = [checkpoint_id(run[1], run[2]) for run in (a, b)]
    hashes = [{}, {}]
    seen = set()
    rows = []
    failures = []
    for block in range(BLOCKS):
        for case in CONDITIONS:
            key = f"{case}-{block:02}"
            x, y = (
                read_record(run[0], case, block, ident)
                for run, ident in zip((a, b), ids, strict=True)
            )
            hashes[0][key] = x.trace_sha256
            hashes[1][key] = y.trace_sha256
            validate_pair(x, y)
            if case not in PRIMARY:
                for i, method in enumerate(MODULES):
                    if method not in SIZES and not np.array_equal(
                        x.predictions[i],
                        y.predictions[i],
                        equal_nan=True,
                    ):
                        raise ValueError(
                            f"Changed supplemental control {method} at {key}",
                        )
                failures.extend(
                    dict(case=case, block=block, method=m, error=f)
                    for m, f in zip(MODULES, x.failures, strict=True)
                    if f
                )
                continue
            if any(x.failures) or x.input_sha256 in seen or len(x.time) != 8001:
                raise ValueError(f"Invalid primary input or failure at {key}")
            seen.add(x.input_sha256)
            first = score(x.predictions, x.reference)
            second = score(y.predictions, y.reference)
            for i, name in enumerate(MODULES):
                valid = np.isfinite(x.predictions[i])
                before = x.predictions[i, valid]
                signed = y.predictions[i, valid] - before
                delta = np.abs(signed)
                if not len(delta) or (name not in SIZES and np.any(delta != 0)):
                    raise ValueError(
                        f"Unsupported or changed control method {name} at {key}",
                    )
                r = dict(
                    case=case,
                    block=block,
                    method=name,
                    valid=len(before),
                    reference_s=timing_value(a[4][key + ".npz"], name),
                    optimized_s=timing_value(b[4][key + ".npz"], name),
                    max_abs_hz=float(np.max(delta)),
                    mean_signed_delta_hz=float(np.mean(signed)),
                    max_tolerance_fraction=float(
                        np.max(delta / (1e-8 + 1e-10 * np.abs(before))),
                    ),
                )
                for w in WINDOWS:
                    if not (np.isfinite(first[w][i]) and np.isfinite(second[w][i])):
                        raise ValueError(f"Missing shared support at {key}")
                    r[w + "_reference_mhz"] = float(first[w][i])
                    r[w + "_optimized_mhz"] = float(second[w][i])
                rows.append(r)
        print(f"Verified {block+1}/{BLOCKS} paired blocks", flush=True)
    for run, traces in zip((a, b), hashes, strict=True):
        if fingerprint([run[1], run[2], traces]) != run[3]["result_sha256"]:
            raise ValueError("Trace set changed after validation")
    if failures != [
        dict(case="N03", block=i, method="esprit", error="ValueError") for i in (14, 47)
    ]:
        raise ValueError("Unexpected control failures")
    methods = [summarize(rows, m) for m in MODULES]
    totals = {}
    for name in SIZES:
        c = Counter()
        for r in counts:
            if r["method"] == name and r["case"] in PRIMARY:
                c.update({key: r[key] for key in reasons})
        if not c[reasons[0]]:
            raise ValueError("No accelerated updates")
        totals[name] = dict(c)
    output.mkdir(parents=True, exist_ok=False)
    for name, data in (("methods", methods), ("scores", rows), ("updates", counts)):
        write_csv(output / (name + ".csv"), data)
    result = dict(
        protocol="339-paired-v1" if portable else "244-paired-v1",
        campaigns=[a[3], b[3]],
        methods=methods,
        compared_samples=len(rows) * 8001,
        finite_samples=sum(r["valid"] for r in rows),
        primary_records=len(seen),
        primary_evaluations=len(rows),
        control_failures=failures,
        primary_updates=totals,
        files={f.name: file_sha(f) for f in output.glob("*.csv")},
    )
    (output / "summary.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n",
        encoding="utf8",
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("reference", "optimized", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    compare(**vars(parser.parse_args()))
