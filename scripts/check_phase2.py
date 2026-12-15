"""Audit Phase 2 matrix keys and reference-aware comparisons without P03 imports."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from collections.abc import Iterable
import hashlib
import json
import math
from pathlib import Path
from typing import Any

import yaml


def load_profile(path: Path) -> dict[str, Any]:
    """Load and validate the portable matrix profile."""
    profile = yaml.safe_load(path.read_text(encoding="utf-8"))
    scenarios, methods = profile["scenarios"], profile["methods"]
    if len(scenarios) != len(set(scenarios)) or len(methods) != len(set(methods)):
        raise ValueError("Scenario and method identifiers must be unique")
    seeds = profile["seeds"]
    if seeds["count"] <= 0 or seeds["step"] <= 0:
        raise ValueError("Seed count and step must be positive")
    expected = len(scenarios) * len(methods) * seeds["count"]
    if expected != profile["expected_positions"]:
        raise ValueError("Declared expected_positions does not match matrix dimensions")
    ibr = profile["ibr_case"]
    if ibr["scenario"] not in scenarios:
        raise ValueError("IBR scenario must belong to the matrix")
    if ibr["expected_positions"] != len(methods) * seeds["count"]:
        raise ValueError("IBR position count does not match methods and seeds")
    return profile


def expected_keys(profile: dict[str, Any]) -> set[tuple[str, str, int]]:
    """Generate scenario/method/seed positions without implying data availability."""
    seed_spec = profile["seeds"]
    seeds = [
        seed_spec["start"] + i * seed_spec["step"] for i in range(seed_spec["count"])
    ]
    return {
        (scenario, method, seed)
        for scenario in profile["scenarios"]
        for method in profile["methods"]
        for seed in seeds
    }


def _canonical_sha256(value: Any) -> str:
    canonical = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def audit_records(
    profile: dict[str, Any],
    records: Iterable[dict[str, Any]],
) -> dict[str, Any]:
    """Check row identity and only calculate deltas for proven same-voltage pairs."""
    expected = expected_keys(profile)
    records = list(records)
    counts: Counter[tuple[str, str, int]] = Counter()
    valid_records: dict[tuple[str, str, int], dict[str, Any]] = {}
    for record in records:
        key = (record["scenario"], record["method"], int(record["seed"]))
        counts[key] += 1
        valid_records.setdefault(key, record)

    duplicates = sorted(key for key, count in counts.items() if count > 1)
    missing = sorted(expected - set(counts))
    extras = sorted(set(counts) - expected)

    by_scenario_seed: dict[tuple[str, int], set[str]] = defaultdict(set)
    for (scenario, _method, seed), record in valid_records.items():
        digest = record.get("voltage_sha256")
        if digest:
            by_scenario_seed[(scenario, seed)].add(digest)
    voltage_mismatches = sorted(
        (scenario, seed)
        for (scenario, seed), digests in by_scenario_seed.items()
        if len(digests) > 1
    )

    ibr_comparisons = []
    ibr_name = profile["ibr_case"]["scenario"]
    for key in sorted(key for key in expected if key[0] == ibr_name):
        record = valid_records.get(key)
        if record is None:
            status = "historical_row_missing"
            deltas = {}
        elif not record.get("historical_voltage_sha256") or not record.get(
            "phase_derived_voltage_sha256",
        ):
            status = "cannot_prove_same_voltage"
            deltas = {}
        elif (
            record["historical_voltage_sha256"]
            != record["phase_derived_voltage_sha256"]
        ):
            status = "different_voltage_requires_new_simulation"
            deltas = {}
        elif not record.get("historical_metrics") or not record.get(
            "phase_derived_metrics",
        ):
            status = "requires_resimulation_or_trace_recalculation"
            deltas = {}
        else:
            historical = record["historical_metrics"]
            corrected = record["phase_derived_metrics"]
            if set(historical) != set(corrected):
                status, deltas = "metric_sets_do_not_match", {}
            else:
                deltas = {}
                for metric in sorted(historical):
                    old, new = historical[metric], corrected[metric]
                    if not isinstance(old, int | float) or not isinstance(
                        new,
                        int | float,
                    ):
                        continue
                    if not math.isfinite(float(old)) or not math.isfinite(float(new)):
                        continue
                    deltas[metric] = float(old) - float(new)
                status = "delta_computed_same_voltage"
        ibr_comparisons.append(
            {"key": key, "status": status, "original_minus_corrected": deltas},
        )

    return {
        "expected_positions": len(expected),
        "observed_records": len(records),
        "unique_positions": len(counts),
        "duplicate_positions": duplicates,
        "missing_position_count": len(missing),
        "missing_positions_sample": missing[:10],
        "unexpected_positions": extras,
        "voltage_mismatches": voltage_mismatches,
        "ibr_expected_positions": profile["ibr_case"]["expected_positions"],
        "ibr_labels": {
            profile["ibr_case"]["historical_label"]: profile["ibr_case"][
                "expected_positions"
            ],
            profile["ibr_case"]["corrected_label"]: profile["ibr_case"][
                "expected_positions"
            ],
        },
        "ibr_corrected_status": profile["ibr_case"]["corrected_status"],
        "non_ibr_positions_unchanged": len(expected)
        - profile["ibr_case"]["expected_positions"],
        "metric_differences_exported": sum(
            len(item["original_minus_corrected"]) for item in ibr_comparisons
        ),
        "ibr_comparisons": ibr_comparisons,
    }


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--profile",
        type=Path,
        default=Path("docs/next/profiles/phase2.yaml"),
    )
    parser.add_argument(
        "--records",
        type=Path,
        help="Optional JSONL audit input; no P03 dependency",
    )
    args = parser.parse_args()
    profile = load_profile(args.profile)
    records = _read_jsonl(args.records) if args.records else []
    report = audit_records(profile, records)
    report["matrix"] = "historical_reference_retained"
    report["ibr_corrected_policy"] = "requires_resimulation"
    if not records:
        report["record_status"] = "inventory_only_no_rows_loaded"
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
