"""Paired RMSE effects recomputed from verified study traces."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import csv
from dataclasses import asdict
import json
import math
from pathlib import Path
from typing import Any

from openfreqbench.application.protocol import rescore
from openfreqbench.io.paired_export import score_rows
from openfreqbench.io.trace_store import (
    DirectoryTraceStore,
    new_directory,
    protocol_from_plan,
)
from openfreqbench.stats.paired_bootstrap import bootstrap_rows


def _rmse(row: Mapping[str, Any] | None) -> float | None:
    if row is None or isinstance(row.get("rmse_hz"), bool):
        return None
    try:
        value = float(row["rmse_hz"])
    except (KeyError, TypeError, ValueError):
        return None
    return value if math.isfinite(value) and value >= 0 else None


def paired_rows(
    rows: Sequence[Mapping[str, Any]],
    seeds: Sequence[int],
    windows: Sequence[str],
    baseline: str,
    candidate: str,
    *,
    seed: int = 42,
    resamples: int = 2000,
    confidence: float = 0.95,
) -> dict[str, Any]:
    """Join saved scores by seed and window, keeping missing and failed pairs visible.

    The effect is candidate minus baseline RMSE in Hz. Other methods are listed
    in the result and do not enter the selected comparison.
    """
    if not baseline or not candidate or baseline == candidate:
        raise ValueError("Expected two distinct method identifiers")
    if not seeds or len(set(seeds)) != len(seeds):
        raise ValueError("Expected distinct planned seeds")
    if not math.isfinite(confidence) or not 0 < confidence < 1:
        raise ValueError("Confidence must be between zero and one")
    if not windows or len(set(windows)) != len(windows):
        raise ValueError("Expected distinct evaluation windows")
    indexed: dict[tuple[int, str, str], Mapping[str, Any]] = {}
    other = set()
    for row in rows:
        key = (row["seed"], row["key"], row["method"])
        if key in indexed or key[0] not in seeds or key[1] not in windows:
            raise ValueError(f"Duplicate or unexpected score identity {key}")
        if any(
            not isinstance(row.get(field), str) or not row[field]
            for field in ("scenario", "signal_sha256")
        ):
            raise ValueError("Missing paired identity")
        indexed[key] = row
        if key[2] not in (baseline, candidate):
            other.add(key[2])
    selected = [
        {**row, "rmse_hz": _rmse(row)}
        for row in rows
        if row["method"] in (baseline, candidate)
    ]
    bootstrap = bootstrap_rows(
        selected,
        seeds,
        seed=seed,
        n_resamples=resamples,
        methods=(candidate, baseline),
        confidence=confidence,
    )
    pairs = []
    summaries = []
    for window in windows:
        for trial_seed in sorted(seeds):
            a = indexed.get((trial_seed, window, baseline))
            b = indexed.get((trial_seed, window, candidate))
            x, y = _rmse(a), _rmse(b)
            reason = None
            delta = None
            if a is None or b is None:
                reason = "missing_pair"
            elif any(a.get(k) != b.get(k) for k in ("scenario", "signal_sha256")):
                raise ValueError(
                    f"Incompatible paired identity for {window}, seed {trial_seed}",
                )
            elif a.get("status") != "ok" or b.get("status") != "ok":
                reason = "status"
            elif x is None or y is None:
                reason = "nonfinite_rmse"
            else:
                delta = y - x
            pairs.append(
                {
                    "seed": trial_seed,
                    "window": window,
                    "scenario": (a or b or {}).get("scenario"),
                    "signal_sha256": (a or b or {}).get("signal_sha256"),
                    "baseline": baseline,
                    "candidate": candidate,
                    "baseline_status": a.get("status") if a else None,
                    "candidate_status": b.get("status") if b else None,
                    "baseline_rmse_hz": x,
                    "candidate_rmse_hz": y,
                    "difference_hz": delta,
                    "excluded_reason": reason,
                },
            )
        info = bootstrap.get(
            window,
            {
                "mean_hz": None,
                "low_hz": None,
                "high_hz": None,
                "planned": len(seeds),
                "observed": 0,
                "eligible": 0,
                "excluded": {"missing_pair": len(seeds)},
            },
        )
        low, high = info["low_hz"], info["high_hz"]
        summaries.append(
            {
                "window": window,
                "mean_hz": info["mean_hz"],
                "low_hz": low,
                "high_hz": high,
                "planned": info["planned"],
                "observed": info["observed"],
                "eligible": info["eligible"],
                "excluded": info["excluded"],
            },
        )
    return {
        "baseline": baseline,
        "candidate": candidate,
        "other_methods": sorted(other),
        "sign": "candidate_minus_baseline",
        "unit": "Hz",
        "confidence": confidence,
        "bootstrap_seed": seed,
        "resamples": resamples,
        "windows": summaries,
        "pairs": pairs,
        "interpretation": "Percentile intervals require at least two complete pairs and describe paired resampling.",
    }


def paired_effects(
    store: DirectoryTraceStore,
    baseline: str,
    candidate: str,
    *,
    seed: int = 42,
    resamples: int = 2000,
    confidence: float = 0.95,
) -> dict[str, Any]:
    """Verify the study and recompute all scores from its saved arrays."""
    info = store.metadata()
    plan = info["plan"]
    names = [method["id"] for method in plan["methods"]]
    if len(set(names)) != len(names) or baseline not in names or candidate not in names:
        raise ValueError("Selected methods must occur once in the study plan")
    protocol = protocol_from_plan(plan)
    rows: list[dict[str, Any]] = []
    for trial in store.read():
        rescored = rescore(trial, protocol)
        for old, new in zip(trial.predictions, rescored.predictions, strict=True):
            if len(old.scores) != len(new.scores):
                raise ValueError("Stored score count differs from the protocol")
            for saved, computed in zip(old.scores, new.scores, strict=True):
                a, b = asdict(saved), asdict(computed)
                for field in a:
                    if (
                        field in ("rmse_hz", "peak_hz")
                        and a[field] is not None
                        and b[field] is not None
                    ):
                        if not math.isclose(
                            a[field],
                            b[field],
                            rel_tol=1e-10,
                            abs_tol=1e-12,
                        ):
                            raise ValueError("Stored score differs from trace evidence")
                    elif a[field] != b[field]:
                        raise ValueError("Stored score differs from trace evidence")
        rows.extend(score_rows(rescored))
    result = paired_rows(
        rows,
        plan["seeds"],
        [w.key for w in protocol.windows],
        baseline,
        candidate,
        seed=seed,
        resamples=resamples,
        confidence=confidence,
    )
    result["plan_sha256"] = info["plan_sha256"]
    result["scenario"] = plan["scenario"]["id"]
    return result


def export_paired_effects(result: dict[str, Any], output: Path) -> Path:
    """Write summary and per-pair CSV plus a complete JSON export to a new directory."""
    with new_directory(output) as stage:
        (stage / "effects.json").write_text(
            json.dumps(result, indent=2, allow_nan=False),
            encoding="utf-8",
        )
        for filename, records in (
            ("windows.csv", result["windows"]),
            ("pairs.csv", result["pairs"]),
        ):
            with (stage / filename).open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(records[0]))
                writer.writeheader()
                writer.writerows(
                    {
                        key: (
                            json.dumps(value, sort_keys=True)
                            if isinstance(value, dict)
                            else value
                        )
                        for key, value in row.items()
                    }
                    for row in records
                )
    return output / "effects.json"
