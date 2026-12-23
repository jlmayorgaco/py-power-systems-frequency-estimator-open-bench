"""Compare a trusted local estimator against saved paired-panel observations."""

from __future__ import annotations

import csv
from html import escape
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Any
from zipfile import BadZipFile, ZipFile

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
_COMPUTED_REASONS = {
    "",
    "control_failure",
    "insufficient_shared_support",
    "duplicate_input",
    "nonfinite_rmse",
}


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
            # Keep historical rounding for ordinary signals. Scale only rows
            # whose squared errors overflow before the final unit conversion.
            with np.errstate(over="ignore", invalid="ignore"):
                error = estimates[:, start:stop][:, mask] - reference[start:stop][mask]
                scores[i] = np.sqrt(np.mean(error**2, axis=1)) * 1000
                for row in np.flatnonzero(~np.isfinite(scores[i])):
                    scale = np.max(np.abs(error[row]))
                    rms = np.sqrt(np.mean((error[row] / scale) ** 2))
                    scores[i, row] = rms * scale * 1000
            scores[i, ~np.isfinite(scores[i])] = np.nan
    return scores, coverage, marginal


def _number(value: float) -> str:
    return f"{value:.12g}" if np.isfinite(value) else ""


def _effects(
    path: Path,
    values: NDArray[np.float64],
    names: list[str],
    label: str,
) -> list[list[str]]:
    # Prevent overflow in bootstrap sums and squared deviations.
    large = (np.abs(values) > np.sqrt(np.finfo(float).max / (4 * BLOCKS))).any(axis=0)
    if large.any():
        scale = np.max(np.abs(values[:, large]), axis=0)
        scaled = values.copy()
        scaled[:, large] /= scale
        mean, lo, hi, se = paired(scaled)
        for result in (mean, lo, hi, se):
            result[large] *= scale
    else:
        mean, lo, hi, se = paired(values)
    rows = [
        [label, name, *(_number(v) for v in (mean[i], lo[i], hi[i], se[i]))]
        for i, name in enumerate(names)
    ]
    with path.open("a", newline="", encoding="utf-8") as stream:
        csv.writer(stream).writerows(rows)
    return rows


def _build_report(
    stage: Path,
    evidence: Path,
    expected_sha256: str | None,
    trusted: dict[str, str] | None,
    candidate: Any,
    saved: Path | None = None,
    audit: dict[str, int] | None = None,
    verified_digest: str | None = None,
) -> int:
    """Score either fresh predictions or retained arrays using the same renderer."""
    plan = read_plan(evidence)
    runtime = read_runtime(evidence)
    profile = fingerprint(plan)
    pin = verified_digest if saved is not None else expected_sha256
    if trusted is not None and fingerprint([profile, runtime, trusted]) != pin:
        raise ValueError("Campaign metadata changed during verification")
    identity = checkpoint_id(profile, runtime)
    names = [s["estimator"] for s in plan["settings"]]
    if len(names) != 16 or len(set(names)) != 16:
        raise ValueError("Expected sixteen distinct controls")
    scores = np.full((len(PRIMARY), BLOCKS, len(SPANS), 17), np.nan)
    shared = np.zeros((len(PRIMARY), BLOCKS, len(SPANS)))
    marginal = np.zeros_like(shared)
    reasons = np.full((len(PRIMARY), BLOCKS, len(SPANS)), "", dtype=object)
    hashes: dict[str, list[tuple[int, int]]] = {}
    trace_hashes = {}
    failed = set()
    traces = stage / "candidate"
    traces.mkdir()
    saved_reasons = {}
    if saved is not None:
        with (saved / "support.csv").open(newline="", encoding="utf-8") as stream:
            for row in csv.DictReader(stream):
                block = row.get("block")
                if (
                    row.get("case") not in PRIMARY
                    or not isinstance(block, str)
                    or not block.isdecimal()
                    or not 0 <= int(block) < BLOCKS
                    or row.get("window") not in SPANS
                    or not isinstance(row.get("reason"), str)
                ):
                    raise ValueError("Invalid candidate support record")
                key = (row["case"], int(block), row["window"])
                if key in saved_reasons:
                    raise ValueError("Duplicate support identity")
                saved_reasons[key] = row["reason"]
            if len(saved_reasons) != len(PRIMARY) * BLOCKS * len(SPANS):
                raise ValueError("Incomplete candidate support records")
    for ci, case in enumerate(PRIMARY):
        predictions = np.full((BLOCKS, 8001), np.nan)
        inputs: list[str] = []
        retained = None
        if saved is not None:
            retained, retained_ids = read_candidate_array(
                saved / "candidate" / f"{case}.npz",
            )
        for rec in records(evidence, case, identity):
            b = rec.block
            if b != len(inputs) or not 0 <= b < BLOCKS:
                raise ValueError("Unexpected record order")
            if trusted is not None and trusted[f"{case}-{b:02}"] != rec.trace_sha256:
                raise ValueError("Observation changed after verification")
            inputs.append(rec.input_sha256)
            hashes.setdefault(rec.input_sha256, []).append((ci, b))
            trace_hashes[f"{case}-{b:02}"] = rec.trace_sha256
            reason = ""
            if retained is None:
                try:
                    predictions[b] = candidate.predict(rec.time, rec.voltage, FS, 60)
                except (Exception, SystemExit) as exc:
                    reason = type(exc).__name__
            else:
                if retained_ids[b] != rec.input_sha256:
                    raise ValueError("Candidate input identity mismatch")
                predictions[b] = retained[b]
                reported = [saved_reasons.get((case, b, w), "") for w in SPANS]
                if reported[0] != reported[1] and any(
                    r not in _COMPUTED_REASONS for r in reported
                ):
                    raise ValueError("Inconsistent candidate exception")
                reason = next(
                    (r for r in reported if r not in _COMPUTED_REASONS),
                    "",
                )
                if reason and (
                    not reason.isidentifier() or np.isfinite(predictions[b]).any()
                ):
                    raise ValueError("Invalid candidate exception")
            if audit is not None:
                audit["candidate_exceptions"] += bool(reason)
                audit["control_failure_trials"] += any(rec.failures)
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
                    reasons[ci, b, wi] = reason or (
                        "insufficient_shared_support"
                        if shared[ci, b, wi] < 0.95
                        else "nonfinite_rmse"
                    )
        if len(inputs) != BLOCKS:
            raise ValueError("Missing panel records")
        if saved is None:
            np.savez(
                traces / f"{case}.npz",
                predictions=predictions,
                input_sha256=np.asarray(inputs),
            )
        else:
            shutil.copyfile(saved / "candidate" / f"{case}.npz", traces / f"{case}.npz")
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
            if (np.abs(delta) > np.finfo(float).max / len(PRIMARY)).any():
                pooled = np.sum(delta / len(PRIMARY), axis=0)
            else:
                pooled = np.mean(delta, axis=0)
            joint_rows.extend(
                _effects(effects, pooled, names, f"All / {window}"),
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


def compare_candidate(
    method: Path,
    evidence: Path,
    output: Path,
    expected_sha256: str | None = None,
) -> int:
    """Evaluate a trusted local method on the primary records."""
    trusted = None
    if expected_sha256 is not None:
        _, _, trusted = verified_inventory(evidence, expected_sha256)
    with new_directory(output) as stage:
        try:
            candidate = load_method(method)
        except (Exception, SystemExit) as exc:
            raise ValueError("Cannot load the trusted local Python estimator") from exc
        return _build_report(stage, evidence, expected_sha256, trusted, candidate)


def read_candidate_array(path: Path) -> tuple[NDArray[np.float64], NDArray[np.str_]]:
    """Read bounded, non-executable arrays from a candidate checkpoint."""
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 5_000_000:
        raise ValueError("Invalid candidate checkpoint")
    try:
        with ZipFile(path) as archive:
            if (
                sorted(archive.namelist()) != ["input_sha256.npy", "predictions.npy"]
                or sum(item.file_size for item in archive.infolist()) > 5_000_000
            ):
                raise ValueError("Invalid candidate archive layout")
        with np.load(path, allow_pickle=False) as saved:
            predictions = saved["predictions"]
            ids = saved["input_sha256"]
    except (BadZipFile, EOFError) as exc:
        raise ValueError("Invalid candidate archive") from exc
    if (
        not isinstance(predictions, np.ndarray)
        or not isinstance(ids, np.ndarray)
        or predictions.shape != (BLOCKS, 8001)
        or predictions.dtype != np.float64
        or np.isinf(predictions).any()
        or ids.shape != (BLOCKS,)
        or ids.dtype.kind != "U"
        or any(
            len(str(value)) != 64
            or any(c not in "0123456789abcdef" for c in str(value))
            for value in ids
        )
    ):
        raise ValueError("Invalid candidate prediction dimensions or identities")
    return predictions, ids


def _digest(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(c in "0123456789abcdef" for c in value)
    )


def verify_candidate(
    result: Path,
    evidence: Path,
    expected_sha256: str,
    candidate_sha256: str | None = None,
) -> dict[str, Any]:
    """Recompute a candidate report without loading or executing candidate code."""
    if not _digest(expected_sha256) or (
        candidate_sha256 is not None and not _digest(candidate_sha256)
    ):
        raise ValueError("Expected lowercase SHA-256 digests")
    expected_files = {
        *(f"candidate/{case}.npz" for case in PRIMARY),
        "scores.csv",
        "support.csv",
        "effects.csv",
        "index.html",
        "manifest.json",
    }
    if result.is_symlink() or not result.is_dir():
        raise ValueError("Expected a local candidate result directory")
    observed = set()
    for path in result.rglob("*"):
        if path.is_symlink():
            raise ValueError("Candidate result contains a symbolic link")
        if path.is_file():
            observed.add(path.relative_to(result).as_posix())
        elif not path.is_dir() or path.relative_to(result).as_posix() != "candidate":
            raise ValueError("Unexpected candidate result entry")
    if observed != expected_files:
        raise ValueError("Candidate result inventory differs")
    manifest_path = result / "manifest.json"
    if manifest_path.stat().st_size > 100_000:
        raise ValueError("Candidate manifest is too large")
    if candidate_sha256 is not None and file_hash(manifest_path) != candidate_sha256:
        raise ValueError("Candidate manifest differs from externally retained digest")
    manifest = json.loads(manifest_path.read_bytes())
    if (
        not isinstance(manifest, dict)
        or manifest.get("schema") != "ofb-panel-candidate-v1"
        or not _digest(manifest.get("candidate_sha256"))
        or manifest.get("mode") not in ("offline", "streaming")
        or manifest.get("verified_evidence_sha256") not in (None, expected_sha256)
        or not isinstance(manifest.get("files"), dict)
        or set(manifest["files"]) != expected_files - {"manifest.json"}
    ):
        raise ValueError("Invalid candidate manifest")
    for name, digest in manifest["files"].items():
        if not _digest(digest) or file_hash(result / name) != digest:
            raise ValueError(f"Candidate file checksum mismatch: {name}")
    _, _, trusted = verified_inventory(evidence, expected_sha256)
    candidate = SimpleNamespace(
        mode=manifest["mode"],
        sha256=manifest["candidate_sha256"],
    )
    audit = {"candidate_exceptions": 0, "control_failure_trials": 0}
    with TemporaryDirectory(prefix="ofb-verify-candidate-") as temp:
        stage = Path(temp)
        failed = _build_report(
            stage,
            evidence,
            manifest.get("verified_evidence_sha256"),
            trusted,
            candidate,
            saved=result,
            audit=audit,
            verified_digest=expected_sha256,
        )
        for name in sorted(expected_files):
            if file_hash(stage / name) != file_hash(result / name):
                raise ValueError(f"Recomputed candidate report differs: {name}")
    return {
        "campaign_sha256": expected_sha256,
        "manifest_sha256": file_hash(manifest_path),
        "planned_trials": len(PRIMARY) * BLOCKS,
        "window_scores": len(PRIMARY) * BLOCKS * len(SPANS) * 17,
        "failed_trials": failed,
        **audit,
    }
