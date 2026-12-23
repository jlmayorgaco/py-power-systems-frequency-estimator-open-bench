"""Local checks for trusted research methods and verified evidence summaries."""

from __future__ import annotations

from collections import Counter
import csv
from pathlib import Path
from typing import Any

import numpy as np

from openfreqbench.adapters.research_method import load_method
from openfreqbench.application.research_types import FS_HZ, NOMINAL_HZ, SAMPLES


def check_method(path: Path) -> dict[str, Any]:
    """Execute a trusted method twice on a deterministic profile-length local signal."""
    method = load_method(path)
    t = np.arange(SAMPLES, dtype=np.float64) / FS_HZ
    voltage = np.sin(2 * np.pi * NOMINAL_HZ * t)
    first = method.predict(t, voltage, FS_HZ, NOMINAL_HZ)
    second = method.predict(t, voltage, FS_HZ, NOMINAL_HZ)
    if not np.array_equal(first, second, equal_nan=True):
        raise ValueError("Reset check failed: repeated fresh runs differ")
    valid = int(np.isfinite(first).sum())
    return {
        "status": "ok" if valid else "no_support",
        "mode": method.mode,
        "method_sha256": method.sha256,
        "samples": len(t),
        "valid": valid,
    }


def verified_diagnostics(
    folder: Path,
    checksum: str,
    summary: list[dict[str, Any]],
) -> dict[str, Any]:
    """Describe verified recorded outcomes without loading or executing a method."""
    import json

    plan = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
    with (folder / "scores.csv").open(encoding="utf-8", newline="") as stream:
        candidates = [
            row for row in csv.DictReader(stream) if row["method"] == "Candidate"
        ]
    failures = {
        (row["scenario"], row["seed"])
        for row in candidates
        if row["reason"] in ("contract error", "execution error", "no valid estimates")
    }
    trials = len({(row["scenario"], row["seed"]) for row in candidates})
    counts = Counter(row["status"] for row in summary)
    return {
        "integrity": {"status": "verified", "manifest_sha256": checksum},
        "candidate_execution": {
            "status": "failed" if failures else "recorded",
            "reexecuted": False,
            "mode": plan["mode"],
            "method_sha256": plan["method_sha256"],
            "planned_trials": trials,
            "failed_trials": len(failures),
        },
        "statistical_support": {
            "status": "withheld" if counts["withheld"] == len(summary) else "available",
            "window_comparisons": dict(sorted(counts.items())),
            "usable_comparisons": counts["ok"] + counts["diagnostic"],
        },
    }
