"""Offline crosswalk and one self-contained trace viewer per tested pair."""

from __future__ import annotations

import csv
from importlib.resources import files
import json
from pathlib import Path
from typing import Any

from jinja2 import Environment, StrictUndefined
import numpy as np

from openfreqbench.application.control_audit import CANDIDATES, CASES, UNPAIRED
from openfreqbench.application.panel_protocol import file_sha


def _series(path: Path) -> dict[str, Any]:
    with np.load(path, allow_pickle=False) as evidence:
        series = {}
        for key, values in evidence.items():
            if key == "time_s":
                continue
            clean = values.astype(object)
            clean[~np.isfinite(values)] = None
            series[key] = clean.tolist()
        return series


def render_audit(output: Path) -> None:
    """Render the freshly generated, local inventory. Refuse partial tables."""
    summary = json.loads((output / "audit.json").read_bytes())
    with (output / "comparison.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    expected = [(m, c) for m, name in CANDIDATES.items() if name for c in CASES]
    if [(r["module"], r["case"]) for r in rows] != expected:
        raise ValueError("Incomplete or reordered comparison table")
    template = Environment(autoescape=True, undefined=StrictUndefined).from_string(
        files("openfreqbench")
        .joinpath("cli/templates/control_audit.html.jinja")
        .read_text(encoding="utf-8"),
    )
    overview = []
    for module, name in CANDIDATES.items():
        if not name:
            continue
        pair = summary["pairs"][module]
        records = [r for r in rows if r["module"] == module]
        series = {}
        for row in records:
            trace = output / "traces" / f"{module}-{row['case']}.npz"
            if file_sha(trace) != row["trace_sha256"]:
                raise ValueError("Trace checksum mismatch")
            series[row["case"]] = _series(trace)
        peaks = [float(r["max_abs_hz"]) for r in records if r.get("max_abs_hz")]
        overview.append(
            dict(
                module=module,
                name=name,
                status=pair["decision"],
                complete=pair["complete"],
                matches=sum(r["result"] == "match" for r in records),
                different=sum(r["result"] == "different" for r in records),
                post=sum(int(r.get("post_differences") or 0) > 0 for r in records),
                support=sum(int(r.get("joint_valid_post") or 0) > 0 for r in records),
                missing=sum(r["result"] == "unavailable" for r in records),
                masks=sum(int(r.get("finite_mismatches") or 0) for r in records),
                maximum=f"{max(peaks):.6g}" if peaks else "—",
            ),
        )
        page = template.render(
            audit=summary,
            module=module,
            name=name,
            pair=pair,
            rows=records,
            traces=series,
        )
        (output / f"{module}.html").write_text(page, encoding="utf-8")
    page = template.render(
        audit=summary,
        module=None,
        pairs=overview,
        unpaired=UNPAIRED,
        n_cases=len(CASES),
        n_records=len(rows),
    )
    (output / "index.html").write_text(page, encoding="utf-8")
