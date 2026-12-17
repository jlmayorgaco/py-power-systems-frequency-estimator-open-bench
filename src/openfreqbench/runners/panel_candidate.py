"""Compare a trusted local estimator against saved paired-panel observations."""

from __future__ import annotations

import csv
from html import escape
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from threadpoolctl import threadpool_limits

from openfreqbench.adapters.research_method import load_method
from openfreqbench.application.panel_protocol import checkpoint_id, fingerprint
from openfreqbench.application.panel_signals import BLOCKS, FS, PRIMARY
from openfreqbench.io.panel import read_plan, read_runtime, records, verified_inventory
from openfreqbench.io.trace_store import file_hash, new_directory, write_json
from openfreqbench.metrics.panel import WINDOWS, paired

SPANS = ("post", "onset")


def shared_scores(
    reference: NDArray[np.float64],
    controls: NDArray[np.float64],
    candidate: NDArray[np.float64],
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
    """Return window RMSE in mHz, shared coverage and candidate coverage."""
    if (
        reference.shape != (8001,)
        or controls.shape != (16, 8001)
        or candidate.shape != (8001,)
    ):
        raise ValueError("Unexpected panel sample dimensions")
    estimates = np.vstack((controls, candidate))
    valid = np.isfinite(estimates) & np.isfinite(reference)[None, :]
    common = np.asarray(valid.all(axis=0), dtype=np.bool_)
    scores = np.full((len(SPANS), 17), np.nan)
    coverage = np.zeros(len(SPANS))
    marginal = np.zeros(len(SPANS))
    for i, name in enumerate(SPANS):
        start, stop = WINDOWS[name]
        mask = common[start:stop]
        coverage[i] = mask.mean()
        marginal[i] = valid[-1, start:stop].mean()
        if coverage[i] >= 0.95:
            error = estimates[:, start:stop][:, mask] - reference[start:stop][mask]
            scores[i] = np.sqrt(np.mean(error**2, axis=1)) * 1000
    return scores, coverage, marginal


def _number(value: float) -> str:
    return f"{value:.12g}" if np.isfinite(value) else ""


def _effects(
    path: Path,
    values: NDArray[np.float64],
    names: list[str],
    label: str,
) -> list[list[str]]:
    mean, lo, hi, se = paired(values)
    rows = [
        [label, name, *(_number(v) for v in (mean[i], lo[i], hi[i], se[i]))]
        for i, name in enumerate(names)
    ]
    with path.open("a", newline="", encoding="utf-8") as stream:
        csv.writer(stream).writerows(rows)
    return rows


def compare_candidate(
    method: Path,
    evidence: Path,
    output: Path,
    expected_sha256: str | None = None,
) -> int:
    """Evaluate a trusted local method on saved observations. Return failed trial count."""
    plan = read_plan(evidence)
    runtime = read_runtime(evidence)
    profile = fingerprint(plan)
    identity = checkpoint_id(profile, runtime)
    names = [s["estimator"] for s in plan["settings"]]
    if len(names) != 16 or len(set(names)) != 16:
        raise ValueError("Expected sixteen distinct controls")
    # Keep only scores and identities in memory. Predictions are written one case at a time.
    scores = np.full((len(PRIMARY), BLOCKS, len(SPANS), 17), np.nan)
    shared = np.zeros((len(PRIMARY), BLOCKS, len(SPANS)))
    marginal = np.zeros_like(shared)
    reasons = np.full((len(PRIMARY), BLOCKS, len(SPANS)), "", dtype=object)
    hashes: dict[str, list[tuple[int, int]]] = {}
    trace_hashes: dict[str, str] = {}
    failed: set[tuple[int, int]] = set()
    with new_directory(output) as stage:
        trusted = None
        if expected_sha256 is not None:
            _, _, trusted = verified_inventory(evidence, expected_sha256)
            if fingerprint([profile, runtime, trusted]) != expected_sha256:
                raise ValueError("Campaign metadata changed during verification")
        try:
            candidate = load_method(method)
        except (Exception, SystemExit) as exc:
            raise ValueError("Cannot load the trusted local Python estimator") from exc

        traces = stage / "candidate"
        traces.mkdir()
        for ci, case in enumerate(PRIMARY):
            predictions = np.full((BLOCKS, 8001), np.nan)
            inputs: list[str] = []
            for rec in records(evidence, case, identity):
                b = rec.block
                if b != len(inputs) or not 0 <= b < BLOCKS:
                    raise ValueError("Unexpected record order")
                if (
                    trusted is not None
                    and trusted[f"{case}-{b:02}"] != rec.trace_sha256
                ):
                    raise ValueError("Observation changed after verification")
                inputs.append(rec.input_sha256)
                hashes.setdefault(rec.input_sha256, []).append((ci, b))
                trace_hashes[f"{case}-{b:02}"] = rec.trace_sha256
                reason = ""
                try:
                    predictions[b] = candidate.predict(rec.time, rec.voltage, FS, 60)
                except (Exception, SystemExit) as exc:
                    reason = type(exc).__name__
                scores[ci, b], shared[ci, b], marginal[ci, b] = shared_scores(
                    rec.reference,
                    rec.predictions,
                    predictions[b],
                )
                if any(rec.failures):
                    reason = reason or "control_failure"
                    scores[ci, b] = np.nan
                for wi in range(len(SPANS)):
                    if reason or not np.isfinite(scores[ci, b, wi]).all():
                        failed.add((ci, b))
                        reasons[ci, b, wi] = reason or "insufficient_shared_support"
            if len(inputs) != BLOCKS:
                raise ValueError("Missing panel records")
            np.savez(
                traces / f"{case}.npz",
                predictions=predictions,
                input_sha256=np.asarray(inputs),
            )

        # A repeated input invalidates all occurrences, including the first.
        for locations in hashes.values():
            if len(locations) > 1:
                for ci, b in locations:
                    scores[ci, b] = np.nan
                    reasons[ci, b, :] = "duplicate_input"
                    failed.add((ci, b))

        with (stage / "support.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(
                (
                    "case",
                    "block",
                    "window",
                    "input_sha256",
                    "trace_sha256",
                    "shared",
                    "candidate",
                    "reason",
                ),
            )
            input_by_location = {loc: h for h, locs in hashes.items() for loc in locs}
            for ci, case in enumerate(PRIMARY):
                for b in range(BLOCKS):
                    for wi, window in enumerate(SPANS):
                        writer.writerow(
                            (
                                case,
                                b,
                                window,
                                input_by_location[ci, b],
                                trace_hashes[f"{case}-{b:02}"],
                                _number(shared[ci, b, wi]),
                                _number(marginal[ci, b, wi]),
                                reasons[ci, b, wi],
                            ),
                        )
        with (stage / "scores.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(("case", "block", "window", "method", "rmse_mhz"))
            for ci, case in enumerate(PRIMARY):
                for b in range(BLOCKS):
                    for wi, window in enumerate(SPANS):
                        for mi, name in enumerate([*names, "Candidate"]):
                            writer.writerow(
                                (case, b, window, name, _number(scores[ci, b, wi, mi])),
                            )

        effects = stage / "effects.csv"
        with effects.open("w", newline="", encoding="utf-8") as stream:
            csv.writer(stream).writerow(
                ("scope", "control", "difference_mhz", "lo95", "hi95", "mc_se"),
            )
        joint_rows: list[list[str]] = []
        with threadpool_limits(limits=1, user_api="blas"):
            for wi, window in enumerate(SPANS):
                # Each block averages all conditions. Missing trials withhold the entire effect.
                delta = scores[:, :, wi, -1, None] - scores[:, :, wi, :16]
                joint_rows.extend(
                    _effects(effects, np.mean(delta, axis=0), names, f"All / {window}"),
                )
                for ci, case in enumerate(PRIMARY):
                    _effects(effects, delta[ci], names, f"{case} / {window}")

        table = "".join(
            "<tr>"
            + "".join(f"<td>{escape(cell or 'Withheld')}</td>" for cell in row)
            + "</tr>"
            for row in joint_rows
        )
        (stage / "index.html").write_text(
            "<!doctype html><html lang='en'><meta charset='utf-8'>"
            "<title>Candidate comparison</title><style>"
            "body{font:16px system-ui;max-width:900px;margin:3rem auto;padding:0 1rem;color:#182638}"
            "table{border-collapse:collapse;width:100%}td,th{padding:.45rem;border-bottom:1px solid #ccd4dd;text-align:left}"
            "th{background:#eaf0f6}a{color:#17579c}</style><h1>Candidate comparison</h1>"
            f"<p>Mode: {escape(candidate.mode)}. Failed trials: {len(failed)} of {len(PRIMARY)*BLOCKS}.</p>"
            "<p>Candidate minus control RMSE in mHz. Negative values favor the candidate. "
            "Intervals are pointwise paired block bootstrap intervals. Conditions have equal weight.</p>"
            "<table><thead><tr><th>Window</th><th>Control</th><th>Difference</th>"
            "<th>Lower 95%</th><th>Upper 95%</th><th>MC SE</th></tr></thead>"
            f"<tbody>{table}</tbody></table>"
            "<p><a href='effects.csv'>All effects</a> · <a href='scores.csv'>Trial scores</a> · "
            "<a href='support.csv'>Support</a> · <a href='manifest.json'>Manifest</a></p>"
            "<p>Synthetic software evidence only. No device latency or standards compliance is established.</p></html>",
            encoding="utf-8",
        )
        write_json(
            stage / "manifest.json",
            {
                "schema": "ofb-panel-candidate-v1",
                "profile_sha256": profile,
                "verified_evidence_sha256": expected_sha256,
                "primary_evidence_sha256": fingerprint(
                    [profile, runtime, trace_hashes],
                ),
                "candidate_sha256": candidate.sha256,
                "mode": candidate.mode,
                "failed_trials": len(failed),
                "planned_trials": len(PRIMARY) * BLOCKS,
                "controls": names,
                "windows": list(SPANS),
                "min_shared": 0.95,
                "files": {
                    p.relative_to(stage).as_posix(): file_hash(p)
                    for p in sorted(stage.rglob("*"))
                    if p.is_file()
                },
            },
        )
    return len(failed)
