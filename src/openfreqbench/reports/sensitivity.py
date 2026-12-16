"""Reproducible, paired sensitivity summaries from stored benchmark scores."""

from __future__ import annotations

from collections import defaultdict
import csv
from dataclasses import asdict, dataclass
import hashlib
from html import escape
import json
import math
from pathlib import Path
from typing import Literal

import numpy as np

Policy = Literal["fixed", "tuned", "oracle"]


@dataclass(frozen=True)
class SensitivityObservation:
    """One saved per-seed score with provenance and evaluation context."""

    profile: str
    scenario: str
    severity: float
    method: str
    window: str
    seed: int
    rmse_hz: float | None
    valid: int
    expected: int
    failed: bool
    prediction_sha256: str
    policy: Policy = "fixed"
    model_weight: float | None = 1.0
    signal_sha256: str = ""
    protocol_id: str = "default"

    def __post_init__(self) -> None:
        if not all(
            (self.profile, self.scenario, self.method, self.window, self.protocol_id),
        ):
            raise ValueError("Observation identity fields must be nonempty")
        if type(self.seed) is not int or self.seed < 0 or self.expected < 0:
            raise ValueError("Seed and expected count must be nonnegative integers")
        if type(self.valid) is not int or not 0 <= self.valid <= self.expected:
            raise ValueError("valid must be between zero and expected")
        if not math.isfinite(self.severity):
            raise ValueError("severity must be finite")
        if self.rmse_hz is not None and (
            not math.isfinite(self.rmse_hz) or self.rmse_hz < 0
        ):
            raise ValueError("rmse_hz must be finite and nonnegative or None")
        if self.policy not in ("fixed", "tuned", "oracle"):
            raise ValueError("Unknown evaluation policy")
        if self.model_weight is not None and (
            not math.isfinite(self.model_weight) or self.model_weight <= 0
        ):
            raise ValueError("Known model weight must be positive and finite")
        if not self.prediction_sha256:
            raise ValueError("Prediction fingerprint is required")


@dataclass(frozen=True)
class SensitivityArtifacts:
    """Generated tables and concise HTML report."""

    cells_csv: Path
    rankings_csv: Path
    report_html: Path


def _percentile_interval(values: list[float]) -> tuple[float | None, float | None]:
    if len(values) < 2:
        return None, None
    rng = np.random.default_rng(42)
    sample = np.asarray(values, dtype=np.float64)
    draws = rng.choice(sample, size=(2000, sample.size), replace=True).mean(axis=1)
    low, high = np.percentile(draws, (2.5, 97.5))
    return float(low), float(high)


def _eligible(row: SensitivityObservation) -> tuple[bool, str]:
    if row.policy == "oracle":
        return False, "oracle policy excluded"
    if row.policy == "tuned":
        return False, "tuned policy excluded from confirmatory analysis"
    if row.model_weight is None:
        return False, "model weight unknown"
    if row.valid != row.expected or row.expected == 0 or row.rmse_hz is None:
        return False, "incomplete coverage or missing RMSE"
    return True, ""


def _assert_protocol_prediction_identity(
    records: tuple[SensitivityObservation, ...],
) -> None:
    fingerprints: dict[tuple[str, str, int, str, str], set[str]] = defaultdict(set)
    for row in records:
        fingerprints[(row.profile, row.scenario, row.seed, row.method, row.window)].add(
            row.prediction_sha256,
        )
    for key, values in fingerprints.items():
        if len(values) > 1:
            raise ValueError(
                "Prediction fingerprint differs within a method across evaluation rules: "
                f"{key}",
            )


def build_sensitivity_tables(
    records: tuple[SensitivityObservation, ...] | list[SensitivityObservation],
    *,
    minimum_coverage: float = 0.8,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Return long scenario cells and two explicit ranking-rule tables."""
    if not 0 < minimum_coverage <= 1:
        raise ValueError("minimum_coverage must be in (0, 1]")
    rows = tuple(records)
    _assert_protocol_prediction_identity(rows)
    groups: dict[tuple[str, str, float, str, str], list[SensitivityObservation]] = (
        defaultdict(list)
    )
    for row in rows:
        groups[
            (row.profile, row.scenario, row.severity, row.method, row.window)
        ].append(row)

    cells: list[dict[str, object]] = []
    for key, observations in sorted(groups.items()):
        profile, scenario, severity, method, window = key
        eligible = [item for item in observations if _eligible(item)[0]]
        reasons = sorted(
            {_eligible(item)[1] for item in observations if not _eligible(item)[0]},
        )
        complete_values = [
            float(item.rmse_hz) for item in eligible if item.rmse_hz is not None
        ]
        coverage = sum(item.valid for item in observations) / max(
            1,
            sum(item.expected for item in observations),
        )
        failures = sum(item.failed for item in observations)
        cell_ok = len(eligible) >= 2 and coverage >= minimum_coverage
        cells.append(
            {
                "profile": profile,
                "scenario": scenario,
                "severity": severity,
                "method": method,
                "window": window,
                "n_observed": len(observations),
                "n_eligible": len(eligible),
                "coverage": coverage,
                "failures": failures,
                "failure_rate": failures / len(observations),
                "mean_rmse_hz": (
                    float(np.mean(complete_values)) if complete_values else None
                ),
                "status": "ok" if cell_ok else "insufficient_support",
                "exclusions": "; ".join(reasons),
                "seeds": ";".join(
                    str(item.seed) for item in sorted(eligible, key=lambda x: x.seed)
                ),
            },
        )

    by_decision: dict[tuple[str, str, float, str], list[dict[str, object]]] = (
        defaultdict(list)
    )
    for cell in cells:
        by_decision[
            (
                str(cell["profile"]),
                str(cell["scenario"]),
                float(str(cell["severity"])),
                str(cell["window"]),
            )
        ].append(cell)
    rankings: list[dict[str, object]] = []
    for decision_key, decision_cells in sorted(by_decision.items()):
        eligible_cells = [item for item in decision_cells if item["status"] == "ok"]
        for rule in ("rmse_only", "failure_then_rmse"):
            ordered = sorted(
                eligible_cells,
                key=(
                    (
                        lambda item: (
                            float(str(item["mean_rmse_hz"])),
                            str(item["method"]),
                        )
                    )
                    if rule == "rmse_only"
                    else (
                        lambda item: (
                            float(item["failure_rate"]),
                            float(str(item["mean_rmse_hz"])),
                            str(item["method"]),
                        )
                    )
                ),
            )
            for rank, item in enumerate(ordered, 1):
                rankings.append(
                    {
                        "profile": decision_key[0],
                        "scenario": decision_key[1],
                        "severity": decision_key[2],
                        "window": decision_key[3],
                        "rule": rule,
                        "rank": rank,
                        "method": item["method"],
                        "mean_rmse_hz": item["mean_rmse_hz"],
                        "failure_rate": item["failure_rate"],
                        "interpretation": "descriptive; rules were not preregistered",
                    },
                )
    return cells, rankings


def _paired_differences(
    records: tuple[SensitivityObservation, ...],
) -> list[dict[str, object]]:
    pairs: dict[
        tuple[str, str, str, str, str, int],
        dict[str, SensitivityObservation],
    ] = defaultdict(dict)
    for row in records:
        if _eligible(row)[0] and row.policy == "fixed":
            pairs[
                (
                    row.profile,
                    row.scenario,
                    str(row.severity),
                    row.window,
                    row.protocol_id,
                    row.seed,
                )
            ][row.method] = row
    comparisons: dict[
        tuple[str, str, str, str, str],
        dict[tuple[str, str], list[float]],
    ] = defaultdict(lambda: defaultdict(list))
    for key, by_method in pairs.items():
        methods = sorted(by_method)
        for index, left in enumerate(methods):
            for right in methods[index + 1 :]:
                a, b = by_method[left], by_method[right]
                if (
                    a.signal_sha256
                    and b.signal_sha256
                    and a.signal_sha256 != b.signal_sha256
                ):
                    continue
                if a.rmse_hz is not None and b.rmse_hz is not None:
                    comparisons[key[:5]][(left, right)].append(a.rmse_hz - b.rmse_hz)
    output = []
    for context, pairs_by_methods in comparisons.items():
        for (left, right), deltas in pairs_by_methods.items():
            low, high = _percentile_interval(deltas)
            output.append(
                {
                    "profile": context[0],
                    "scenario": context[1],
                    "severity": context[2],
                    "window": context[3],
                    "protocol_id": context[4],
                    "method_a": left,
                    "method_b": right,
                    "n_pairs": len(deltas),
                    "mean_delta_a_minus_b_hz": float(np.mean(deltas)),
                    "ci95_low_hz": low,
                    "ci95_high_hz": high,
                    "seeds": ";".join(
                        str(seed)
                        for seed in sorted(
                            key[-1]
                            for key, methods in pairs.items()
                            if (key[0], key[1], key[2], key[3], key[4]) == context
                            and left in methods
                            and right in methods
                        )
                    ),
                    "inference": "confirmatory only if protocol and hypotheses were preregistered",
                },
            )
    return output


def _ibr_contrasts(
    records: tuple[SensitivityObservation, ...],
) -> list[dict[str, object]]:
    """Pair each IBR scenario against control scenarios by method, seed, and window."""
    indexed: dict[tuple[str, str, float, str, str, int], SensitivityObservation] = {}
    for row in records:
        if _eligible(row)[0] and row.policy == "fixed":
            indexed[
                (
                    row.profile,
                    row.method,
                    row.severity,
                    row.window,
                    row.scenario,
                    row.seed,
                )
            ] = row
    contexts = {(key[0], key[1], key[2], key[3]) for key in indexed}
    output: list[dict[str, object]] = []
    for profile, method, severity, window in sorted(contexts):
        scenarios = {
            key[4] for key in indexed if key[:4] == (profile, method, severity, window)
        }
        ibr_scenarios = sorted(
            scenario for scenario in scenarios if scenario.lower().startswith("ibr")
        )
        control_scenarios = sorted(
            scenario for scenario in scenarios if not scenario.lower().startswith("ibr")
        )
        for ibr_scenario in ibr_scenarios:
            for control_scenario in control_scenarios:
                deltas = []
                seeds = []
                for seed in sorted(
                    {
                        key[5]
                        for key in indexed
                        if key[:4] == (profile, method, severity, window)
                    },
                ):
                    ibr = indexed.get(
                        (profile, method, severity, window, ibr_scenario, seed),
                    )
                    control = indexed.get(
                        (profile, method, severity, window, control_scenario, seed),
                    )
                    if (
                        ibr is not None
                        and control is not None
                        and ibr.rmse_hz is not None
                        and control.rmse_hz is not None
                    ):
                        deltas.append(float(ibr.rmse_hz) - float(control.rmse_hz))
                        seeds.append(seed)
                low, high = _percentile_interval(deltas)
                output.append(
                    {
                        "profile": profile,
                        "method": method,
                        "severity": severity,
                        "window": window,
                        "ibr_scenario": ibr_scenario,
                        "control_scenario": control_scenario,
                        "n_pairs": len(deltas),
                        "mean_delta_ibr_minus_control_hz": (
                            float(np.mean(deltas)) if deltas else None
                        ),
                        "ci95_low_hz": low,
                        "ci95_high_hz": high,
                        "seeds": ";".join(map(str, seeds)),
                        "interpretation": "descriptive; controls must be scientifically compatible",
                    },
                )
    return output


def _protocol_differences(
    records: tuple[SensitivityObservation, ...],
) -> list[dict[str, object]]:
    """Compare alternate score rules only when the underlying prediction is identical."""
    grouped: dict[
        tuple[str, str, str, float, str, str, int],
        SensitivityObservation,
    ] = {}
    for row in records:
        if _eligible(row)[0] and row.policy == "fixed":
            grouped[
                (
                    row.profile,
                    row.scenario,
                    row.method,
                    row.severity,
                    row.window,
                    row.protocol_id,
                    row.seed,
                )
            ] = row
    contexts = {(key[:5]) for key in grouped}
    output: list[dict[str, object]] = []
    for context in sorted(contexts):
        protocols = sorted({key[5] for key in grouped if key[:5] == context})
        for index, left_protocol in enumerate(protocols):
            for right_protocol in protocols[index + 1 :]:
                deltas: list[float] = []
                seeds: list[int] = []
                context_keys = [key for key in grouped if key[:5] == context]
                for seed in sorted({key[6] for key in context_keys}):
                    left = grouped.get((*context, left_protocol, seed))
                    right = grouped.get((*context, right_protocol, seed))
                    if left is not None and right is not None:
                        if left.prediction_sha256 != right.prediction_sha256:
                            raise ValueError(
                                "Cannot attribute a score-rule change to rules: prediction hashes differ",
                            )
                        if left.rmse_hz is not None and right.rmse_hz is not None:
                            deltas.append(right.rmse_hz - left.rmse_hz)
                            seeds.append(seed)
                low, high = _percentile_interval(deltas)
                output.append(
                    {
                        "profile": context[0],
                        "scenario": context[1],
                        "method": context[2],
                        "severity": context[3],
                        "window": context[4],
                        "protocol_a": left_protocol,
                        "protocol_b": right_protocol,
                        "n_pairs": len(deltas),
                        "mean_delta_b_minus_a_hz": (
                            float(np.mean(deltas)) if deltas else None
                        ),
                        "ci95_low_hz": low,
                        "ci95_high_hz": high,
                        "seeds": ";".join(map(str, seeds)),
                    },
                )
    return output


def write_sensitivity_report(
    records: tuple[SensitivityObservation, ...] | list[SensitivityObservation],
    output_dir: Path,
    *,
    hypotheses: tuple[str, ...] = (),
    minimum_coverage: float = 0.8,
) -> SensitivityArtifacts:
    """Write long cells, rankings, paired deltas, and a self-contained HTML summary."""
    saved = tuple(records)
    cells, rankings = build_sensitivity_tables(saved, minimum_coverage=minimum_coverage)
    pairs = _paired_differences(saved)
    ibr = _ibr_contrasts(saved)
    protocol_deltas = _protocol_differences(saved)
    for cell in cells:
        cell["hypotheses"] = "; ".join(hypotheses)
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    cells_path = destination / "sensitivity_cells.csv"
    ranks_path = destination / "sensitivity_rankings.csv"
    html_path = destination / "sensitivity_report.html"
    for path, rows in ((cells_path, cells), (ranks_path, rankings)):
        fields = list(dict.fromkeys(key for row in rows for key in row))
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields or ["status"])
            writer.writeheader()
            writer.writerows(rows)
    paired_path = destination / "sensitivity_paired_differences.csv"
    paired_fields = list(dict.fromkeys(key for row in pairs for key in row))
    with paired_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=paired_fields or ["status"])
        writer.writeheader()
        writer.writerows(pairs)
    ibr_path = destination / "sensitivity_ibr_contrasts.csv"
    ibr_fields = list(dict.fromkeys(key for row in ibr for key in row))
    with ibr_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=ibr_fields or ["status"])
        writer.writeheader()
        writer.writerows(ibr)
    protocol_path = destination / "sensitivity_protocol_differences.csv"
    protocol_fields = list(dict.fromkeys(key for row in protocol_deltas for key in row))
    with protocol_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=protocol_fields or ["status"])
        writer.writeheader()
        writer.writerows(protocol_deltas)
    fingerprint = hashlib.sha256(
        json.dumps(
            [asdict(item) for item in saved],
            sort_keys=True,
            allow_nan=False,
        ).encode(),
    ).hexdigest()
    title = "OpenFreqBench sensitivity analysis"
    hypothesis_html = (
        "".join(f"<li>{escape(item)}</li>" for item in hypotheses)
        or "<li>None supplied</li>"
    )
    cell_rows = "".join(
        "<tr>"
        + "".join(
            f"<td>{escape(str(row.get(field, '')))}</td>"
            for field in (
                "profile",
                "scenario",
                "method",
                "window",
                "mean_rmse_hz",
                "coverage",
                "failure_rate",
                "status",
                "exclusions",
                "hypotheses",
            )
        )
        + "</tr>"
        for row in cells
    )
    pair_rows = "".join(
        "<tr>"
        + "".join(
            f"<td>{escape(str(row.get(field, '')))}</td>"
            for field in (
                "scenario",
                "window",
                "method_a",
                "method_b",
                "n_pairs",
                "mean_delta_a_minus_b_hz",
                "ci95_low_hz",
                "ci95_high_hz",
                "seeds",
            )
        )
        + "</tr>"
        for row in pairs
    )
    html_path.write_text(
        "<!doctype html><html lang='en'><meta charset='utf-8'><title>"
        + title
        + "</title><h1>"
        + title
        + "</h1><p>Input SHA-256: <code>"
        + fingerprint
        + "</code></p><p>Rankings are descriptive; paired intervals are confirmatory only under a preregistered protocol.</p><h2>Hypotheses</h2><ul>"
        + hypothesis_html
        + "</ul><h2>Scenario and method cells</h2><table><thead><tr><th>Profile</th><th>Scenario</th><th>Method</th><th>Window</th><th>Mean RMSE Hz</th><th>Coverage</th><th>Failure rate</th><th>Status</th><th>Exclusions</th><th>Hypotheses</th></tr></thead><tbody>"
        + cell_rows
        + "</tbody></table><h2>Paired differences (method A minus method B)</h2><table><thead><tr><th>Scenario</th><th>Window</th><th>Method A</th><th>Method B</th><th>N pairs</th><th>Mean delta Hz</th><th>95% CI low</th><th>95% CI high</th><th>Seeds</th></tr></thead><tbody>"
        + pair_rows
        + "</tbody></table></html>",
        encoding="utf-8",
    )
    return SensitivityArtifacts(cells_path, ranks_path, html_path)
