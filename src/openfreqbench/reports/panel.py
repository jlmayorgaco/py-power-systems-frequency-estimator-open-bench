"""Offline HTML for the fixed panel. Only verified, machine-generated tables are embedded."""

from __future__ import annotations

import csv
from importlib.resources import files
import json
import math
from pathlib import Path
from statistics import fmean
from typing import Any

from jinja2 import Environment, StrictUndefined

from openfreqbench.application.panel_signals import CONDITIONS, PRIMARY

Row = dict[str, Any]


def _rows(output: Path, table: str) -> list[Row]:
    with (output / f"{table}.csv").open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def _num(value: Any) -> str:
    return "Withheld" if value in ("", None) else f"{float(value):,.4g}"


def _failure_examples(output: Path) -> list[Row]:
    """Keep failure provenance visible without loading all trial scores into memory."""
    examples = []
    with (output / "scores.csv").open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            if row["failure"]:
                examples.append(
                    {
                        key: row[key]
                        for key in ("estimator", "case", "block", "failure")
                    },
                )
                if len(examples) == 8:
                    break
    return examples


def render_page(output: Path) -> None:
    summary = json.loads((output / "summary.json").read_bytes())
    plan = json.loads((output / "plan.json").read_bytes())
    names = [item["estimator"] for item in plan["settings"]]
    cells = _rows(output, "cells")
    stats = _rows(output, "methods")
    inputs = _rows(output, "inputs")
    timing = _rows(output, "timing")
    for fps in ("50", "100"):
        usable = [r for r in timing if r["fps"] == fps and r["status"] == "ok"]
        summary["fps" + fps] = dict(
            n=len(usable),
            flips=sum(int(r["reversal"]) for r in usable),
            margin=sum(int(r["margin10"]) for r in usable),
        )
    fixed = [
        float(r["constant60_mhz"])
        for r in inputs
        if r["case"] in PRIMARY and r["block"] == "0"
    ]
    summary["constant"] = fmean(fixed)
    summary["stationary"] = sum(v == 0 for v in fixed)
    summary["min_shared"] = min(
        float(row["post_shared"]) for row in cells if row["case"] in PRIMARY
    )
    summary["startup"] = min(
        float(row["startup_shared"]) for row in cells if row["case"] in PRIMARY
    )
    summary["no_pulses"] = sum(
        row["case"] == "N03" and row["onset_nonzero_noise_samples"] == "0"
        for row in inputs
    )

    def noise(code: str) -> Row:
        samples = [float(row["realized_db"]) for row in inputs if row["case"] == code]
        return dict(
            case=code,
            kind=CONDITIONS[code].noise,
            low=min(samples),
            high=max(samples),
            pooled=-10 * math.log10(fmean(10 ** (-v / 10) for v in samples)),
        )

    by_method = {
        name: {(r["scope"], r["window"]): r for r in stats if r["estimator"] == name}
        for name in names
    }
    ordered = sorted(
        names,
        key=lambda m: float(by_method[m]["equal_cases", "post"]["mean_mhz"] or "inf"),
    )
    pairs = [
        [
            r[k]
            for k in (
                "scope",
                "window",
                "a",
                "b",
                "mean_mhz",
                "lo95",
                "hi95",
                "mcse_mhz",
            )
        ]
        for r in _rows(output, "pairs")
    ]
    contrasts = _rows(output, "contrasts")
    page = files("openfreqbench") / "cli" / "templates" / "panel.html.jinja"
    env = Environment(autoescape=True, undefined=StrictUndefined)
    env.filters["num"] = _num
    template = env.from_string(page.read_text(encoding="utf-8"))
    html = template.render(
        summary=summary,
        failures=_failure_examples(output) if summary["method_failures"] else [],
        plan=plan,
        names=names,
        ordered=ordered,
        by_method=by_method,
        conditions=CONDITIONS,
        primary=PRIMARY,
        cells=cells,
        pairs=pairs,
        contrasts=contrasts,
        changes=list(dict.fromkeys(row["contrast"] for row in contrasts)),
        noise=[noise(case) for case in ("F34", "N01", "N02", "N03")],
    )
    (output / "index.html").write_bytes(html.encode("utf-8"))
