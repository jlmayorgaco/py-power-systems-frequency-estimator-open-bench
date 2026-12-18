"""Independently reduce the frozen #238 traces against ZeroCrossing."""

from __future__ import annotations

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path

import numpy as np

if __package__:
    from .catalog238 import BLOCKS, EXTRAS, LIMITS, PLAYBACK, WINDOWS, encode, sha

else:
    from catalog238 import BLOCKS, EXTRAS, LIMITS, PLAYBACK, WINDOWS, encode, sha


def stats(values):

    x = np.asarray(values, dtype=float)

    if not len(x):
        return dict(mean=None, mcse=None, p95_abs=None, max_abs=None, reversal=None)

    return dict(
        mean=float(x.mean()),
        mcse=float(x.std(ddof=1) / np.sqrt(len(x))) if len(x) > 1 else None,
        p95_abs=float(np.percentile(np.abs(x), 95)),
        max_abs=float(np.abs(x).max()),
        reversal=int(x.min() < 0 < x.max()),
    )


def write(path, rows):

    if not rows:
        return

    with path.open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))

        writer.writeheader()

        writer.writerows(rows)


def paired_window(y, ref, anchor, start, stop):

    a, b, r = y[start:stop], anchor[start:stop], ref[start:stop]

    common = np.isfinite(a) & np.isfinite(b) & np.isfinite(r)

    fraction = float(common.sum() / (stop - start))

    if fraction < 0.95:
        return fraction, None

    delta = np.sqrt(np.mean((a[common] - r[common]) ** 2)) - np.sqrt(
        np.mean((b[common] - r[common]) ** 2),
    )

    return fraction, float(delta)


def plot(output, cells):

    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    fig = Figure(figsize=(8, 4))

    FigureCanvasAgg(fig)

    ax = fig.subplots()

    for budget in LIMITS:
        values = [r for r in cells if r["budget"] == budget and r["window"] == "post"]

        ax.bar(budget, sum(r["published"] for r in values), label=budget)

    ax.set(ylabel="Published scenario-method cells", xlabel="Structural latency budget")

    fig.savefig(output / "eligibility.png", dpi=140)


def classification_status(method, c, profile):
    if method == "Baseline_Passthrough":
        return "negative-control"
    if method == "PI_GRU":
        return "unavailable-training-split"
    if c["reference_kind"] != "analytic":
        return "no-independent-reference"
    if method == EXTRAS[0] and c["nominal"] != 60:
        return "incompatible-nominal"
    if method not in EXTRAS and profile["methods"][method]["spec"]["is_three_phase"]:
        return "incompatible-channels"
    return "attempt"


def planned_blocks(name, method, c, profile):
    status = classification_status(method, c, profile)
    if name == PLAYBACK or status not in ("attempt", "negative-control"):
        return 0
    return BLOCKS if c["stochastic"] else 1


def verify_classes(classes, profile):
    for row in classes:
        name, method = row["scenario"], row["method"]
        c = profile["scenarios"][name]
        status = classification_status(method, c, profile)
        planned = planned_blocks(name, method, c, profile)
        expected = dict(
            status=status,
            domain=c["domain"],
            access=c["access"],
            nominal=str(c["nominal"]),
            stratum=c["stratum"],
            planned=str(planned),
        )
        if any(row[k] != v for k, v in expected.items()):
            raise ValueError(f"Classification mismatch {name}/{method}")


def reduce(profile_path, evidence, output):

    profile = json.loads(profile_path.read_bytes())

    complete = json.loads((evidence / "complete.json").read_bytes())

    source = Path(__file__).with_name("catalog238.py").read_text(encoding="utf8")

    identity = sha(encode(profile) + source.encode())

    if complete["identity"] != identity:
        raise ValueError("Frozen runner identity mismatch")

    methods = sorted(profile["methods"]) + EXTRAS

    anchor = methods.index("ZeroCrossing")

    scenarios = profile["scenarios"]

    jobs = {
        (name, block)
        for name, c in scenarios.items()
        if name != PLAYBACK
        for block in range(BLOCKS if c["stochastic"] else 1)
    }

    expected = {f"{name}-{block:02}" for name, block in jobs}

    folder = evidence / "traces"

    actual = {p.stem for p in folder.glob("*.npz")}

    stamps = {p.stem for p in folder.glob("*.sha256")}

    if actual != expected or stamps != expected or complete["records"] != len(jobs):
        raise ValueError("Trace inventory mismatch")

    with (evidence / "classification.csv").open(encoding="utf8", newline="") as f:
        classes = list(csv.DictReader(f))

    expected_classes = {(n, m) for n in scenarios for m in profile["methods"]}

    if (
        len(classes) != 1120
        or {(r["scenario"], r["method"]) for r in classes} != expected_classes
    ):
        raise ValueError("Classification inventory mismatch")

    verify_classes(classes, profile)
    output.mkdir(parents=True, exist_ok=False)

    groups = {}

    seen = defaultdict(set)

    cross = defaultdict(int)

    status_counts = defaultdict(int)

    with (output / "blocks.csv").open("w", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "scenario",
                "block",
                "method",
                "window",
                "budget",
                "status",
                "common_fraction",
                "delta_hz",
            ],
        )

        writer.writeheader()

        for name, block in sorted(jobs):
            path = folder / f"{name}-{block:02}.npz"

            if sha(path.read_bytes()) != path.with_suffix(".sha256").read_text(
                encoding="ascii",
            ):
                raise ValueError(f"Checksum mismatch {path.name}")

            with np.load(path, allow_pickle=False) as a:
                if (
                    str(a["identity"]) != identity
                    or str(a["scenario"]) != name
                    or int(a["block"]) != block
                ):
                    raise ValueError("Record identity mismatch")

                t, v, ref, y = (a[k] for k in ("time", "voltage", "reference", "hz"))

                input_id = sha(t.astype("<f8").tobytes() + v.astype("<f8").tobytes())

                if input_id != str(a["input_id"]) or input_id in seen[name]:
                    raise ValueError("Input identity mismatch or duplicate")

                seen[name].add(input_id)

                cross[input_id] += 1

                if (
                    y.shape != (len(methods), len(t))
                    or ref.shape != t.shape
                    or v.shape != t.shape
                    or not np.allclose(np.diff(t), 0.0001, rtol=0, atol=1e-12)
                ):
                    raise ValueError("Invalid trace layout")

                meta = json.loads(str(a["methods"]))

                if [r["name"] for r in meta] != methods:
                    raise ValueError("Method identity mismatch")

                for i, method in enumerate(methods):
                    status_counts[meta[i]["status"]] += 1

                    for window, (start, stop) in WINDOWS.items():
                        for budget, limit in LIMITS.items():
                            key = (name, method, window, budget)

                            group = groups.setdefault(
                                key,
                                dict(attempted=0, failed=0, withheld=0, values=[]),
                            )

                            status = meta[i]["status"]

                            latency = meta[i]["latency"]

                            frac, delta = None, None

                            if status.startswith("failed:") or status in (
                                "no valid estimates",
                                "contract error",
                                "execution error",
                            ):
                                group["attempted"] += 1

                                group["failed"] += 1

                            elif status == "negative-control":
                                group["attempted"] += 1

                                group["withheld"] += 1

                            elif status != "ok":
                                group["withheld"] += 1

                            elif latency is None or latency > limit:
                                group["attempted"] += 1

                                group["withheld"] += 1

                                status = "latency-withheld"

                            else:
                                group["attempted"] += 1

                                if meta[anchor]["status"] != "ok":
                                    status = "anchor-unavailable"

                                    group["withheld"] += 1

                                else:
                                    frac, delta = paired_window(
                                        y[i],
                                        ref,
                                        y[anchor],
                                        start,
                                        stop,
                                    )

                                    if delta is None:
                                        status = "coverage-withheld"

                                        group["withheld"] += 1

                                    else:
                                        group["values"].append(delta)

                            writer.writerow(
                                dict(
                                    scenario=name,
                                    block=block,
                                    method=method,
                                    window=window,
                                    budget=budget,
                                    status=status,
                                    common_fraction=frac,
                                    delta_hz=delta,
                                ),
                            )

    cells = []

    for name, c in scenarios.items():
        for method in methods:
            planned = planned_blocks(name, method, c, profile)
            for window in WINDOWS:
                for budget in LIMITS:
                    g = groups.get(
                        (name, method, window, budget),
                        dict(attempted=0, failed=0, withheld=0, values=[]),
                    )

                    n = len(g["values"])

                    eligible = planned > 0 and n / planned >= 0.95

                    summary = stats(g["values"] if eligible else [])

                    cells.append(
                        dict(
                            scenario=name,
                            method=method,
                            window=window,
                            budget=budget,
                            nominal=c["nominal"],
                            stratum=c["stratum"],
                            domain=c["domain"],
                            access=c["access"],
                            planned=planned,
                            attempted=g["attempted"],
                            failed=g["failed"],
                            eligible_blocks=n,
                            withheld=planned - n - g["failed"],
                            published=int(eligible),
                            **summary,
                        ),
                    )

    write(output / "cells.csv", cells)

    sensitivity = []

    for key in sorted(
        {
            (
                r["nominal"],
                r["stratum"],
                r["domain"],
                r["access"],
                r["window"],
                r["budget"],
            )
            for r in cells
        },
    ):
        subset = [
            r
            for r in cells
            if (
                r["nominal"],
                r["stratum"],
                r["domain"],
                r["access"],
                r["window"],
                r["budget"],
            )
            == key
            and r["published"]
        ]

        families = defaultdict(list)

        methods_by_id = defaultdict(list)

        for r in subset:
            methods_by_id[r["method"]].append(r["mean"])

        method_means = []

        for method, values in methods_by_id.items():
            family = (
                profile["methods"].get(method, {}).get("spec", {}).get("family", method)
            )

            value = float(np.mean(values))

            method_means.append(value)

            families[family].append(value)

        sensitivity.append(
            dict(
                zip(
                    ("nominal", "stratum", "domain", "access", "window", "budget"),
                    key,
                    strict=True,
                ),
                eligible_cells=len(subset),
                families=len(families),
                equal_method_mean=(
                    float(np.mean(method_means)) if method_means else None
                ),
                equal_family_mean=(
                    float(np.mean([np.mean(v) for v in families.values()]))
                    if families
                    else None
                ),
            ),
        )

    write(output / "sensitivity.csv", sensitivity)

    strata = {}

    fields = ("nominal", "stratum", "domain", "access", "window", "budget")

    for r in cells:
        key = tuple(r[k] for k in fields)

        g = strata.setdefault(
            key,
            dict(planned=0, attempted=0, failed=0, eligible_blocks=0, withheld=0),
        )

        for k in g:
            g[k] += r[k]

    write(
        output / "strata.csv",
        [dict(zip(fields, k, strict=True), **v) for k, v in strata.items()],
    )

    plot(output, cells)

    (output / "audit.json").write_text(
        json.dumps(
            dict(
                identity=identity,
                records=len(jobs),
                classifications=len(classes),
                unique_inputs=len(cross),
                repeated_across_scenarios=sum(v - 1 for v in cross.values()),
                statuses=dict(status_counts),
            ),
            indent=2,
        ),
        encoding="utf8",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)

    p.add_argument(
        "--profile",
        type=Path,
        default=Path("docs/next/protocols/catalog238.json"),
    )

    p.add_argument("--evidence", type=Path, required=True)

    p.add_argument("--output", type=Path, required=True)

    args = p.parse_args()

    reduce(args.profile, args.evidence, args.output)
