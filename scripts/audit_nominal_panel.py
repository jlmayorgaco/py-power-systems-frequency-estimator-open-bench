"""Audit the fixed 60 Hz control against verified paired-209-v1 traces.

Primary summaries weight conditions equally within each block. Supplemental
controls are reported separately. Differences are method minus control, so
positive values favor the control. All 60 blocks are required for inference.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np

from openfreqbench.application.panel_protocol import MODULES, checkpoint_id, fingerprint
from openfreqbench.application.panel_signals import BLOCKS, CONDITIONS, PRIMARY
from openfreqbench.io.panel import (
    read_plan,
    read_record,
    read_runtime,
    verified_inventory,
)
from openfreqbench.metrics.panel import FS_HZ, paired

WINDOWS = {"onset": 200, "post": 5000}
CONTROL = "fixed_60_hz"


def trial_scores(time, reference, estimates, failures, samples):
    """Return common-support scores and coverage on the original event grid."""
    time = np.asarray(time)
    reference = np.asarray(reference)
    estimates = np.asarray(estimates)
    if estimates.shape != (16, reference.size) or time.shape != reference.shape:
        raise ValueError("Expected 16 estimates and matching time and reference")
    if len(failures) != 16:
        raise ValueError("Expected 16 failure statuses")
    event = reference.size - 5001
    span = slice(event + 1, event + 1 + samples)
    if event < 0 or samples <= 0 or event + 1 + samples > reference.size:
        raise ValueError("Insufficient time grid")
    f = reference[span]
    y = estimates[:, span]
    valid = np.isfinite(y) & np.isfinite(f)[None, :]
    valid[np.asarray([bool(reason) for reason in failures])] = False
    common = valid.all(axis=0)
    coverage = float(common.mean())
    scores = np.full(17, np.nan)
    if coverage >= 0.95:
        errors = np.vstack((y[:, common], np.full(common.sum(), 60.0))) - f[common]
        scores = np.sqrt(np.mean(errors**2, axis=1)) * 1000
    return scores, coverage, valid.mean(axis=1)


def groups():
    """Freeze primary strata and exploratory family groups; keep controls separate."""
    result = {"all_primary": list(PRIMARY)}
    result["nominal_constant"] = [
        c
        for c in PRIMARY
        if CONDITIONS[c].family not in ("Ramp", "Ringdown", "Step", "Composite")
        and not (CONDITIONS[c].family == "Modulation" and CONDITIONS[c].value != "AM")
    ]
    constant = set(result["nominal_constant"])
    result["dynamic_trajectory"] = [c for c in PRIMARY if c not in constant]
    result["ramps_F01_F09"] = [
        c for c in PRIMARY if c in {f"F{i:02}" for i in range(1, 10)}
    ]
    for family in sorted({CONDITIONS[c].family for c in PRIMARY}):
        result["family_" + family.lower()] = [
            c for c in PRIMARY if CONDITIONS[c].family == family
        ]
    for c in CONDITIONS:
        if c not in PRIMARY:
            result["supplement_" + c] = [c]
    return result


def summarize(values, cases):
    """Equal-condition block means, with no omission of missing trials."""
    if not cases:
        raise ValueError("Empty group")
    return np.mean(np.stack([values[c] for c in cases]), axis=0)


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def clean_number(x):
    return float(x) if np.isfinite(x) else None


def run(campaign: Path, expected: str, output: Path):
    if output.exists():
        raise FileExistsError(f"Output must be a new directory: {output}")
    key, failure_count, hashes = verified_inventory(campaign, expected)
    contract = read_plan(campaign)
    runtime = read_runtime(campaign)
    if fingerprint([fingerprint(contract), runtime, hashes]) != key:
        raise ValueError("Campaign metadata changed after verification")
    identity = checkpoint_id(fingerprint(contract), runtime)
    values = {w: {} for w in WINDOWS}
    trial_rows, failure_rows = [], []
    for case in CONDITIONS:
        values_for_case = {w: [] for w in WINDOWS}
        for block in range(BLOCKS):
            record = read_record(campaign, case, block, identity)
            if record.trace_sha256 != hashes[f"{case}-{block:02}"]:
                raise ValueError("Trace changed after verification")
            for method, reason in zip(MODULES, record.failures, strict=True):
                if reason:
                    failure_rows.append(
                        dict(case=case, block=block, method=method, reason=reason),
                    )
            for window, samples in WINDOWS.items():
                scores, coverage, marginal = trial_scores(
                    record.time,
                    record.reference,
                    record.predictions,
                    record.failures,
                    samples,
                )
                values_for_case[window].append(scores)
                for i, method in enumerate([*MODULES, CONTROL]):
                    trial_rows.append(
                        dict(
                            case=case,
                            block=block,
                            window=window,
                            method=method,
                            rmse_mhz=clean_number(scores[i]),
                            shared_coverage=coverage,
                            marginal_coverage=float(marginal[i]) if i < 16 else None,
                            failure=record.failures[i] if i < 16 else "",
                        ),
                    )
        for w in WINDOWS:
            values[w][case] = np.asarray(values_for_case[w])
    summary = []
    for window in WINDOWS:
        for group, cases in groups().items():
            block_values = summarize(values[window], cases)
            contrasts = block_values[:, :16] - block_values[:, 16, None]
            matrix = np.column_stack((block_values, contrasts))
            mean, lo, hi, se = paired(matrix)
            labels = [*MODULES, CONTROL, *MODULES]
            for i, label in enumerate(labels):
                summary.append(
                    dict(
                        window=window,
                        group=group,
                        method=label,
                        statistic="rmse" if i < 17 else "method_minus_control",
                        planned_blocks=BLOCKS,
                        complete_blocks=int(np.isfinite(matrix[:, i]).sum()),
                        mean_mhz=clean_number(mean[i]),
                        lower_mhz=clean_number(lo[i]),
                        upper_mhz=clean_number(hi[i]),
                        mcse_mhz=clean_number(se[i]),
                    ),
                )
    output.mkdir(parents=True)
    write_csv(output / "trials.csv", trial_rows)
    write_csv(output / "summary.csv", summary)
    (output / "failures.json").write_text(
        json.dumps(failure_rows, indent=2),
        encoding="utf-8",
    )
    provenance = dict(
        campaign_sha256=key,
        failure_count=failure_count,
        trace_sha256=hashes,
        plan_sha256=hashlib.sha256((campaign / "plan.json").read_bytes()).hexdigest(),
        runtime_sha256=hashlib.sha256(
            (campaign / "runtime.json").read_bytes(),
        ).hexdigest(),
        windows_samples=WINDOWS,
        fs_hz=FS_HZ,
        groups=groups(),
        control_hz=60,
        min_shared=0.95,
        bootstrap_seed=2092026,
        resamples=10000,
        contrast="method minus control",
        missing="withhold entire column if any block is missing",
        weighting="equal conditions within block; equal blocks",
    )
    (output / "provenance.json").write_text(
        json.dumps(provenance, indent=2),
        encoding="utf-8",
    )
    (output / "summary.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    inventory = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(output.iterdir())
    }
    (output / "manifest.json").write_text(
        json.dumps(inventory, indent=2),
        encoding="utf-8",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    run(args.campaign, args.expected_sha256, args.output)


if __name__ == "__main__":
    main()
