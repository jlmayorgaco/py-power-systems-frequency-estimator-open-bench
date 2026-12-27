"""Validate the matched guarded #244 / portable #337 and browser #338 runs."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from statistics import median

from scripts.bench338 import METHODS
from scripts.report233 import load, write_csv
from scripts.subspace244 import REASONS as CONTROL
from scripts.subspace337 import REASONS

from openfreqbench.application.panel_protocol import file_sha
from openfreqbench.application.panel_signals import BLOCKS, CONDITIONS, PRIMARY


def check_portable(left, right):
    first, second = (s["runtime"].copy() for s in (left, right))
    old, new = (v.pop("optional_backend", {}) for v in (first, second))
    if (
        first != second
        or old.get("name") != "guarded-subspace-244-v1"
        or old.get("reasons") != list(CONTROL)
        or new.get("name") != "portable-subspace-337-v1"
        or new.get("reasons") != list(REASONS)
        or not old.get("kernels")
        or old["kernels"] != new.get("kernels")
        or not new.get("solver_sha256")
        or any(left[k] != right[k] for k in ("workers", "baseline_sha256", "protocol"))
        or any(
            s["historical_failures"] != 2
            or s["timings_sha256"] != s["audited_timings_sha256"]
            for s in (left, right)
        )
    ):
        raise ValueError("Campaigns do not isolate the portable backend")


def check_browser(report, manifest, binary, baseline):
    inputs = load(manifest)
    data = load(report)
    wrapper = Path(__file__).resolve().parents[1] / "web/panel/wasm338.js"
    if (
        data["schema"] != "subspace338-v1"
        or inputs["schema"] != data["schema"]
        or inputs["baseline"] != baseline
        or data["baseline"] != baseline
        or data["manifest"] != file_sha(manifest)
        or data["wasm"] != file_sha(binary)
        or data["wrapper"] != file_sha(wrapper)
        or inputs["methods"] != list(METHODS)
        or inputs["primary"] != list(PRIMARY)
        or data["external_requests"] != 0
        or not 1 <= data["workers"] <= 16
        or not all(
            math.isfinite(data[k]) and data[k] > 0 for k in ("wall_s", "init_ms")
        )
    ):
        raise ValueError("Changed browser or grading inputs")
    expected = {(c, b, m) for c in CONDITIONS for b in range(BLOCKS) for m in METHODS}
    inputs_by_key = {
        (r["case"], f["block"]): r for f in inputs["files"] for r in f["records"]
    }
    if len(inputs_by_key) != len(CONDITIONS) * BLOCKS:
        raise ValueError("Missing browser inputs")
    for r in data["rows"]:
        key = (r["case"], r["block"], r["method"])
        if key not in expected:
            raise ValueError("Unexpected or duplicated browser record")
        expected.remove(key)
        src = inputs_by_key[key[:2]]
        n = r["n"]
        if (
            r["input"] != src["input"]
            or n != src["n"]
            or n != (6001 if key[0].startswith("H") else 8001)
            or not math.isfinite(r["ms"])
            or r["ms"] <= 0
            or len(r["counts"]) != 5
            or sum(r["counts"]) != n
            or r["counts"][4] != r["ambiguous"]
            or any(type(v) is not int or v < 0 for v in r["counts"])
            or any(
                type(r[k]) is not int or not 0 <= r[k] <= n
                for k in ("valid", "changed", "outside")
            )
            or not all(math.isfinite(r[k]) and r[k] >= 0 for k in ("ratio", "maxHz"))
            or r["valid"] + r["changed"] > n
            or r["outside"] > r["valid"]
            or (r["ratio"] > 1) != bool(r["outside"])
        ):
            raise ValueError(f"Invalid browser row {key}")
        if key[0] in PRIMARY and (
            not r["valid"] or r["changed"] or r["outside"] or r["ambiguous"]
        ):
            raise ValueError(f"Browser prediction mismatch {key}")
    if expected:
        raise ValueError("Missing browser results")
    methods, controls = [], []
    for name in METHODS:
        rows = [r for r in data["rows"] if r["method"] == name]
        scored = [r for r in rows if r["case"] in PRIMARY]
        extra = [r for r in rows if r["case"] not in PRIMARY]
        methods.append(
            dict(
                method=name,
                records=len(scored),
                valid=sum(r["valid"] for r in scored),
                max_hz=max(r["maxHz"] for r in scored),
                median_ms=median(r["ms"] for r in scored),
            ),
        )
        controls.append(
            dict(
                method=name,
                records=len(extra),
                affected=sum(bool(r["changed"] or r["outside"]) for r in extra),
                **{
                    k: sum(r[k] for r in extra)
                    for k in ("changed", "outside", "ambiguous")
                },
            ),
        )
    return dict(
        methods=methods,
        controls=controls,
        **{k: v for k, v in data.items() if k != "rows"},
    )


def reduce(reference, optimized, output, browser, manifest, binary):
    from scripts.report244 import compare

    check = check_browser(
        browser,
        manifest,
        binary,
        load(optimized / "summary.json")["baseline_sha256"],
    )
    summary = compare(reference, optimized, output, portable=True)
    rows = load(browser)["rows"]
    write_csv(
        output / "browser.csv",
        [{k: v for k, v in r.items() if k != "counts"} for r in rows],
    )
    summary["browser"] = check
    summary["files"]["browser.csv"] = file_sha(output / "browser.csv")
    (output / "summary.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n",
        encoding="utf8",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for field in ("reference", "optimized", "output", "browser", "manifest", "binary"):
        p.add_argument("--" + field, type=Path, required=True)
    reduce(**vars(p.parse_args()))
