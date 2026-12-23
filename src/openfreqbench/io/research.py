"""Portable artifacts for a single candidate. Verification reads numerical data only."""

from __future__ import annotations

from collections.abc import Iterator
import csv
from io import StringIO
import json
from pathlib import Path
from typing import Any
from zipfile import BadZipFile, ZipFile

import numpy as np

from openfreqbench.application.identity import array_id, digest
from openfreqbench.application.research import (
    Row,
    observations,
    plan_experiment,
    schedule,
)
from openfreqbench.application.research_types import (
    CASES,
    FS_HZ,
    METHODS,
    NOMINAL_HZ,
    SAMPLES,
    Trial,
)
from openfreqbench.io.trace_store import file_hash, write_json
from openfreqbench.metrics.research import (
    pair_rows,
    score_trial,
    summarize,
    summarize_pairs,
)
from openfreqbench.metrics.research_controls import control_rows, summarize_controls

_EXTRA = ("controls", "pairs")

_FILES = ("plan.json", "scores.csv", "summary.csv", "summary.json", "index.html")
_ARRAYS = ("time", "voltage", "reference", "predictions", "reasons")
_REASONS = (None, "no valid estimates", "contract error", "execution error")
_MANIFEST = "ofb-research-evidence-v1"


def _json(path: Path) -> Row:
    def unique(items: list[tuple[str, Any]]) -> Row:
        data = dict(items)
        if len(data) != len(items):
            raise ValueError("Duplicate JSON key")
        return data

    value = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    if not isinstance(value, dict):
        raise ValueError(f"Expected an object in {path.name}")
    return value


def trace_name(scenario: str, seed: int) -> str:
    return f"traces/{scenario}-{seed}.npz"


def write_trial(folder: Path, trial: Trial) -> None:
    """Persist every planned prediction. A nonfinite value denotes a missing estimate."""
    with (folder / trace_name(trial.scenario, trial.seed)).open("xb") as stream:
        np.savez_compressed(
            stream,
            time=trial.time,
            voltage=trial.voltage,
            reference=trial.reference,
            predictions=trial.predictions,
            reasons=np.array(
                [_REASONS.index(r) for r in trial.reasons],
                dtype=np.uint8,
            ),
        )


def _trial(path: Path, scenario: str, seed: int) -> Trial:
    try:
        with ZipFile(path) as archive:
            if sorted(archive.namelist()) != sorted(f"{k}.npy" for k in _ARRAYS) or any(
                member.file_size > 3 * SAMPLES * 8 + 1024
                for member in archive.infolist()
            ):
                raise ValueError("Unexpected arrays or size")
        with np.load(path, allow_pickle=False) as saved:
            t, v, f, y, codes = (saved[key] for key in _ARRAYS)
    except (OSError, TypeError, EOFError, ValueError, BadZipFile) as exc:
        raise ValueError(f"Invalid trace {path.name}") from exc
    if (
        not all(isinstance(a, np.ndarray) for a in (t, v, f, y, codes))
        or codes.dtype != np.uint8
        or codes.shape != (len(METHODS),)
        or (codes >= len(_REASONS)).any()
        or y.shape != (len(METHODS), SAMPLES)
        or any(a.dtype != np.float64 for a in (t, v, f, y))
        or any(a.shape != (SAMPLES,) for a in (t, v, f))
        or np.isinf(y).any()
    ):
        raise ValueError(f"Invalid trace layout in {path.name}")
    reasons = tuple(_REASONS[code] for code in codes)
    if any(
        (reason is None) != bool(np.isfinite(row).any())
        for reason, row in zip(reasons, y, strict=True)
    ):
        raise ValueError("Inconsistent method status and validity")
    reference_t, reference_v, reference_f, _ = observations(scenario, seed)
    if (
        not np.array_equal(t, reference_t)
        or not np.allclose(v, reference_v, rtol=0, atol=1e-12)
        or not np.allclose(f, reference_f, rtol=0, atol=1e-12)
    ):
        raise ValueError(
            f"Input or reference differs from the planned realization in {path.name}",
        )
    return Trial(
        scenario,
        seed,
        digest([array_id(t), array_id(v), FS_HZ, NOMINAL_HZ]),
        t,
        v,
        f,
        y,
        reasons,
    )


def read_trials(folder: Path, plan: Row) -> Iterator[Trial]:
    for name, seed in schedule(plan):
        yield _trial(folder / trace_name(name, seed), name, seed)


def _csv(rows: list[Row]) -> bytes:
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def tables(
    folder: Path,
    plan: Row,
    *,
    verify: bool = False,
) -> tuple[list[Row], list[Row], Trial, dict[str, list[Row]]]:
    """Score saved traces in fixed order. Hold only the first planned example in memory."""
    rows = []
    extra: dict[str, list[Row]] = (
        {k: [] for k in _EXTRA} if "diagnostics" in plan else {}
    )
    diagnostics: dict[str, list[Row]] = {}
    example = None
    for trial in read_trials(folder, plan):
        if example is None:
            example = trial
        rows.extend(score_trial(trial))
        if extra:
            extra["controls"].extend(control_rows(trial, plan["mode"]))
            extra["pairs"].extend(pair_rows(trial))
    if example is None:
        raise ValueError("Empty experiment")
    seeds = list(range(plan["seed"], plan["seed"] + plan["trials"]))
    summary = summarize(rows, list(CASES), seeds)
    files = {
        "scores.csv": _csv(rows),
        "summary.csv": _csv(summary),
        "summary.json": (json.dumps(summary, indent=2, allow_nan=False) + "\n").encode(
            "utf-8",
        ),
    }
    if extra:
        diagnostics["controls"] = summarize_controls(
            extra["controls"],
            list(CASES),
            seeds,
        )
        diagnostics["pairs"] = summarize_pairs(extra["pairs"], list(CASES), seeds)
        for key, details in extra.items():
            files[f"{key}.csv"] = _csv(details)
            files[f"{key}_summary.csv"] = _csv(diagnostics[key])
    for name, body in files.items():
        path = folder / name
        if verify:
            if path.read_bytes() != body:
                raise ValueError(f"Rescoring disagrees with {name}")
        else:
            with path.open("xb") as stream:
                stream.write(body)
    return rows, summary, example, diagnostics


def _inventory(folder: Path, plan: Row) -> dict[str, str]:
    expected = set(_FILES)
    if "diagnostics" in plan:
        expected.update(f"{key}{s}.csv" for key in _EXTRA for s in ("", "_summary"))
    expected.update(trace_name(name, seed) for name, seed in schedule(plan))
    expected.update(
        f"figures/{name}.{ext}"
        for name in ("voltage", "tracking", "effects")
        for ext in ("svg", "pdf")
    )
    permitted = expected | {"manifest.json", "manifest.sha256"}
    for path in folder.rglob("*"):
        key = path.relative_to(folder).as_posix()
        if path.is_symlink() or (path.is_dir() and key not in ("figures", "traces")):
            raise ValueError("Unexpected link or directory in benchmark")
        if not path.is_dir() and key not in permitted:
            raise ValueError(f"Unexpected file {key}")
    return {name: file_hash(folder / name) for name in sorted(expected)}


def seal(folder: Path, plan: Row) -> str:
    write_json(
        folder / "manifest.json",
        {"schema": _MANIFEST, "files": _inventory(folder, plan)},
    )
    checksum = file_hash(folder / "manifest.json")
    (folder / "manifest.sha256").write_text(
        checksum + "\n",
        encoding="ascii",
        newline="\n",
    )
    return checksum


def verify_benchmark(
    folder: Path,
    *,
    expected_sha256: str | None = None,
) -> tuple[str, list[Row]]:
    """Check inventory, reconstruct inputs and recompute scores without any candidate code."""
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("Expected a local benchmark directory")
    for name in ("manifest.json", "manifest.sha256", "plan.json"):
        if (folder / name).is_symlink():
            raise ValueError("Symlinked metadata is not supported")
    checksum = file_hash(folder / "manifest.json")
    if expected_sha256 is not None and checksum != expected_sha256:
        raise ValueError("Manifest differs from the independently retained digest")
    if (folder / "manifest.sha256").read_bytes() != (checksum + "\n").encode("ascii"):
        raise ValueError("Manifest checksum mismatch")
    manifest = _json(folder / "manifest.json")
    if (
        manifest.get("schema") != _MANIFEST
        or not isinstance(manifest.get("files"), dict)
        or manifest["files"].get("plan.json") != file_hash(folder / "plan.json")
    ):
        raise ValueError("Evidence inventory or checksum mismatch")
    plan = _json(folder / "plan.json")
    if not {"mode", "method_sha256", "seed", "trials"} <= plan.keys():
        raise ValueError("Incomplete research plan")
    expected = plan_experiment(
        plan["mode"],
        plan["method_sha256"],
        plan["seed"],
        plan["trials"],
    )
    if "diagnostics" not in plan:
        # The same development tag also produced pre-diagnostic archives.
        expected.pop("diagnostics")
    version = plan.get("package_version")
    if version != expected["package_version"] and isinstance(version, str):
        raise ValueError(
            f"Report requires OpenFreqBench {version[:48]!r}. "
            f"Installed version is {expected['package_version']!r}. "
            "Use the original verified distribution and environment to rescore this report.",
        )
    if digest(expected) != digest(plan):
        raise ValueError("Unsupported or inconsistent research plan")
    if manifest != {"schema": _MANIFEST, "files": _inventory(folder, plan)}:
        raise ValueError("Evidence inventory or checksum mismatch")
    from openfreqbench.reports.research import report_html

    rows, summary, example, diagnostics = tables(folder, plan, verify=True)
    if (folder / "index.html").read_bytes() != report_html(
        plan,
        rows,
        summary,
        example,
        diagnostics,
    ).encode("utf-8"):
        raise ValueError("Report HTML disagrees with the recomputed evidence")
    return checksum, summary
