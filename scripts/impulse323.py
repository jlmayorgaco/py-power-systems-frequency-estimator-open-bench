"""Audit EKF abstentions on verified research-v1 evidence without changing its scores."""

from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from openfreqbench.application.research_types import (
    CASES,
    FS_HZ,
    METHODS,
    SAMPLES,
    Trial,
)
from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.io.research import _json, _trial, trace_name, verify_benchmark
from openfreqbench.io.trace_store import file_hash
from openfreqbench.metrics.research import MIN_COVERAGE, _interval, _validate_trial

IMPULSE = CASES[-1]
START = FS_HZ // 2
ARCHIVE = "ec417b1e028a7509e1344b91409eaa01125b63fee5e9f2b17d4dd1da5d0a0eea"
METHOD = "136ff936204968ff3bfd19fe3d630ee7b9f12564746664320bd3d06b0852b7bd"
SEEDS = (41000, 8123700)


def classify(value: float, valid: bool) -> str:
    """These limits apply after warmup and only to the original EKF_Freq."""
    if not math.isfinite(value):
        if valid:
            raise ValueError("Non-finite EKF result marked valid")
        return "nonfinite"
    if not 40 <= value <= 80:
        if valid:
            raise ValueError("Out-of-band EKF result marked valid")
        return "below_40" if value < 40 else "above_80"
    return "valid" if valid else "other_invalid"


def replay(trial: Trial) -> dict[str, int]:
    """Record the rejected internal values by category after a full, causal warmup."""
    model = EstimatorRegistry.build("EKF_Freq", config={"fs": float(FS_HZ)})
    saved = trial.predictions[METHODS.index("EKF_Freq")]
    counts: Counter[str] = Counter()
    for i, (v, t) in enumerate(zip(trial.voltage, trial.time, strict=True)):
        out = model.update(float(v), float(t))
        if out.valid != bool(np.isfinite(saved[i])) or (
            out.valid and out.frequency_hz != saved[i]
        ):
            raise ValueError(f"EKF replay differs on seed {trial.seed}, sample {i}")
        if i >= START:
            counts[classify(out.frequency_hz, out.valid)] += 1
    return dict(counts)


def trial_summary(trial: Trial) -> dict[str, Any]:
    """Retain marginal and shared denominators, including every failed arm."""
    _validate_trial(trial)
    if trial.scenario != IMPULSE:
        raise ValueError("Expected the impulsive condition")
    y = trial.predictions[:, START:]
    reference = trial.reference[START:]
    mask = np.isfinite(y) & np.isfinite(reference)[None, :]
    for i, reason in enumerate(trial.reasons):
        if reason is not None:
            mask[i] = False
    common = mask.all(axis=0)
    result: dict[str, Any] = dict(
        seed=trial.seed,
        signal_sha256=trial.signal_sha256,
        common=int(common.sum()),
        expected=common.size,
        failures=trial.reasons,
    )
    for i, name in ((0, "RAEKF"), (2, "EKF_Freq")):
        valid = mask[i]
        result[name] = int(valid.sum())
        result[name + "_conditional_rmse_hz"] = (
            float(np.sqrt(np.mean((y[i, valid] - reference[valid]) ** 2)))
            if valid.any()
            else None
        )
    return result


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if (
        len(rows) != 60
        or {r["seed"] for r in rows} not in [set(range(s, s + 60)) for s in SEEDS]
        or len({r["signal_sha256"] for r in rows}) != 60
    ):
        raise ValueError("Expected 60 independent, distinct trials")
    if any(
        r["expected"] != SAMPLES - START
        or not (
            0
            <= r["common"]
            <= min(r["RAEKF"], r["EKF_Freq"])
            <= max(r["RAEKF"], r["EKF_Freq"])
            <= r["expected"]
        )
        for r in rows
    ):
        raise ValueError("Invalid availability denominator")
    effects = [(r["RAEKF"] - r["EKF_Freq"]) / r["expected"] for r in rows]
    eligible = sum(
        r["common"] >= MIN_COVERAGE * r["expected"] and not any(r["failures"])
        for r in rows
    )
    summary: dict[str, Any] = dict(
        planned=len(rows),
        eligible=eligible,
        expected=sum(r["expected"] for r in rows),
        available_delta=math.fsum(effects) / len(effects),
        ci95=_interval(effects),
        accuracy_contrast=(
            "see verified common-support report"
            if eligible == len(rows)
            else "withheld"
        ),
    )
    for name in ("EKF_Freq", "RAEKF"):
        errors = [
            r[name + "_conditional_rmse_hz"]
            for r in rows
            if r[name + "_conditional_rmse_hz"] is not None
        ]
        summary[name] = dict(
            valid=sum(r[name] for r in rows),
            trials_with_any_estimate=len(errors),
            mean_conditional_rmse_hz=(
                math.fsum(errors) / len(errors) if errors else None
            ),
        )
    return summary


def audit(archive: Path | None, studies: list[tuple[Path, str]]) -> dict[str, Any]:
    """Check original and repeated controls, rescore all records and replay raw EKF."""
    if archive is not None:
        verify_benchmark(archive, expected_sha256=ARCHIVE)
        archived = _json(archive / "plan.json")
        if archived["seed"] != SEEDS[0] or archived["trials"] != 60:
            raise ValueError("Unexpected archived study")
    identities: set[str] = set()
    result: dict[str, Any] = {
        "archive_sha256": ARCHIVE if archive is not None else None,
        "method_sha256": METHOD,
        "scope": "G3_E13, steady [0.5,2) seconds",
        "RAEKF_defaults": EstimatorRegistry.get("RAEKF").default_config(),
    }
    for (folder, expected), first in zip(studies, SEEDS, strict=True):
        verify_benchmark(folder, expected_sha256=expected)
        plan = _json(folder / "plan.json")
        if (
            plan["method_sha256"] != METHOD
            or plan["mode"] != "streaming"
            or plan["seed"] != first
            or plan["trials"] != 60
        ):
            raise ValueError("Unexpected candidate or split")
        rows = []
        rejected: Counter[str] = Counter()
        for seed in range(first, first + 60):
            key = trace_name(IMPULSE, seed)
            trial = _trial(folder / key, IMPULSE, seed)
            if trial.signal_sha256 in identities:
                raise ValueError("Repeated observation")
            identities.add(trial.signal_sha256)
            row = trial_summary(trial)
            if first == SEEDS[0] and archive is not None:
                old = _trial(archive / key, IMPULSE, seed)
                if (
                    old.signal_sha256 != trial.signal_sha256
                    or old.reasons[1:] != trial.reasons[1:]
                    or not np.array_equal(
                        old.predictions[1:],
                        trial.predictions[1:],
                        equal_nan=True,
                    )
                ):
                    raise ValueError("Previously saved controls changed")
            if first == SEEDS[0]:
                row["ekf_replay"] = replay(trial)
                rejected.update(row["ekf_replay"])
            rows.append(row)
        result[str(first)] = {
            "manifest_sha256": expected,
            "summary": summarize(rows),
            "raw_replay": dict(rejected) if rejected else None,
            "trials": rows,
        }
        if file_hash(folder / "manifest.json") != expected:
            raise ValueError("Manifest changed during audit")
    return result


def coverage_svg(report: dict[str, Any]) -> str:
    """Draw every individual coverage value including zero, independent of score eligibility."""
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1010" height="465" viewBox="0 0 1010 465" role="img">',
        "<title>G3 E13 | Sample availability per trial</title>",
        "<desc>Each trial has 15,000 planned samples. The final split includes one RAEKF trial with no valid estimates.</desc>",
        '<rect width="1010" height="465" fill="white"/>',
        '<g font-family="Arial, sans-serif" font-size="14" fill="#102e50">',
        '<text x="60" y="35" font-size="22" font-weight="bold">Impulsive noise | Valid samples per trial (%)</text>',
        '<text x="60" y="66" fill="#006878">RAEKF (circles)</text>',
        '<text x="225" y="66" fill="#b0481b">EKF_Freq (squares)</text>',
        '<text x="440" y="66">Dashed line: 95% minimum on common samples</text>',
    ]
    for i, seed in enumerate(SEEDS):
        x = 65 + 480 * i
        label = "Original inputs" if not i else "New inputs"
        parts.append(
            f'<text x="{x}" y="104" font-size="16" font-weight="bold">{label} | Seeds {seed} to {seed+59}</text>',
        )
        for pct in (0, 25, 50, 75, 95, 100):
            y = 385 - 2.5 * pct
            line = (
                'stroke="#686868" stroke-dasharray="5 4"'
                if pct == 95
                else 'stroke="#d4e0e8"'
            )
            parts.append(f'<path d="M{x} {y}h407" {line}/>')
            if pct != 95:
                parts.append(
                    f'<text x="{x-10}" y="{y+5}" text-anchor="end">{pct}</text>',
                )
        for j, row in enumerate(report[str(seed)]["trials"]):
            px = x + 6.9 * j
            if j in (0, 15, 30, 45, 59):
                parts.append(
                    f'<text x="{px:.1f}" y="409" text-anchor="middle">{j}</text>',
                )
            for name in ("RAEKF", "EKF_Freq"):
                py = 385 - 250 * row[name] / row["expected"]
                if name == "RAEKF":
                    parts.append(
                        f'<circle cx="{px:.1f}" cy="{py:.2f}" r="2.9" fill="#006878"/>',
                    )
                else:
                    parts.append(
                        f'<rect x="{px-2.5:.1f}" y="{py-2.5:.2f}" width="5" height="5" fill="#b0481b"/>',
                    )
        parts.append(
            f'<text x="{x+203}" y="438" text-anchor="middle">Trial index</text>',
        )
    parts.extend(["</g>", "</svg>", ""])
    return "\n".join(parts)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--archive",
        type=Path,
        help="Compare diagnostic controls with the frozen #277 archive",
    )
    source.add_argument(
        "--replication",
        action="store_true",
        help="Fresh run only. No claim of agreement with the frozen #277 archive.",
    )
    parser.add_argument(
        "--study",
        nargs=2,
        metavar=("DIRECTORY", "SHA256"),
        action="append",
        required=True,
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--svg", type=Path)
    args = parser.parse_args()
    report = audit(args.archive, [(Path(p), d) for p, d in args.study])
    if args.svg:
        with args.svg.open("x", encoding="utf8", newline="\n") as plot:
            plot.write(coverage_svg(report))
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
