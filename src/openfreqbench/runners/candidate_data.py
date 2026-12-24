"""Read verified saved trials without importing a candidate or changing evidence."""

from __future__ import annotations

from collections.abc import Callable, Iterator
import csv
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from openfreqbench.application.panel_protocol import checkpoint_id, fingerprint
from openfreqbench.application.panel_signals import (
    BLOCKS,
    CONDITIONS,
    EVENT,
    PRIMARY,
    SEED,
)
from openfreqbench.application.research import Row
from openfreqbench.application.research_types import (
    CASES,
    EVENT_S,
    FS_HZ,
    METHODS,
    NOMINAL_HZ,
    Trial,
)
from openfreqbench.io.panel import read_plan, read_record, read_runtime
from openfreqbench.io.research import _json, _trial, trace_name, verify_benchmark
from openfreqbench.io.trace_store import file_hash
from openfreqbench.metrics.event_windows import WindowSpan, event_windows
from openfreqbench.metrics.panel import WINDOWS
from openfreqbench.metrics.research import STEADY
from openfreqbench.runners.panel_candidate import read_candidate_array, verify_candidate


@dataclass(frozen=True)
class Case:
    """Block numbers are zero-based. The panel uses SeedSequence([seed, block])."""

    name: str
    label: str
    methods: tuple[str, ...]
    blocks: int
    event: int | None
    windows: dict[str, tuple[int, int]]
    read: Callable[[int], Trial]
    duplicates: frozenset[int] = frozenset()


def _research_case(source: Path, plan: Row, files: Row, name: str) -> Case:
    def read(block: int) -> Trial:
        seed = plan["seed"] + block
        key = trace_name(name, seed)
        if file_hash(source / key) != files[key]:
            raise ValueError("Research observation changed")
        return _trial(source / key, name, seed)

    event = name == CASES[0]
    spans = {}
    for window in event_windows(NOMINAL_HZ) if event else (STEADY,):
        span = WindowSpan.resolve(window, FS_HZ, EVENT_S if event else 0.0)
        spans[window.key] = (span.start, span.stop)
    return Case(
        name,
        name.replace("_", " "),
        METHODS,
        plan["trials"],
        int(EVENT_S * FS_HZ) if event else None,
        spans,
        read,
    )


def _panel_case(
    source: Path,
    campaign: Path,
    manifest: Row,
    identity: str,
    support: dict[tuple[str, int], dict[str, str]],
    name: str,
) -> Case:
    key = f"candidate/{name}.npz"
    if file_hash(source / key) != manifest["files"][key]:
        raise ValueError("Candidate arrays changed")
    predictions, inputs = read_candidate_array(source / key)

    def read(block: int) -> Trial:
        rec = read_record(campaign, name, block, identity)
        record = support[name, block]
        if (
            rec.trace_sha256 != record["trace_sha256"]
            or inputs[block] != rec.input_sha256
        ):
            raise ValueError("Panel observation changed")
        error: str | None = record["reason"]
        if error in {
            "",
            "control_failure",
            "duplicate_input",
            "insufficient_shared_support",
            "nonfinite_rmse",
        }:
            error = None
        return Trial(
            name,
            SEED,
            rec.input_sha256,
            rec.time,
            rec.voltage,
            rec.reference,
            np.vstack((predictions[block], rec.predictions)),
            (error, *rec.failures),
        )

    spec = CONDITIONS[name]
    unit = {
        "Ramp": " Hz/s",
        "Step": " Hz",
        "Magnitude": "%",
        "Harmonics": "%",
        "Interference": " Hz",
        "Phase": " deg",
        "Ringdown": " dB SNR",
    }.get(spec.family, "")
    label = (
        "Undisturbed tone"
        if spec.family == "Tone"
        else f"{spec.family} / {spec.value}{unit}"
    )
    return Case(
        name,
        label,
        ("Candidate", *manifest["controls"]),
        BLOCKS,
        EVENT,
        {w: WINDOWS[w] for w in ("onset", "early", "recovery", "late", "post")},
        read,
        frozenset(
            b for b in range(BLOCKS) if support[name, b]["reason"] == "duplicate_input"
        ),
    )


def verified_cases(
    source: Path,
    expected: str,
    campaign: Path | None,
    campaign_sha256: str | None,
) -> tuple[Row, Iterator[Case]]:
    """Require an external manifest pin for both workflows, plus the panel campaign pin."""
    if (campaign is None) != (campaign_sha256 is None):
        raise ValueError("Supply both campaign and campaign digest for panel results")
    if campaign is None:
        verify_benchmark(source, expected_sha256=expected)
        plan = _json(source / "plan.json")
        files = _json(source / "manifest.json")["files"]
        meta = dict(
            profile=plan["profile"],
            mode=plan["mode"],
            candidate_sha256=plan["method_sha256"],
            source_sha256=expected,
            baseline_revision=plan["package_version"],
            settings=plan["controls"],
            seed=plan["seed"],
            bootstrap_seed=plan["bootstrap_seed"],
            blocks=plan["trials"],
            methods=list(METHODS),
        )
        cases = (_research_case(source, plan, files, k) for k in CASES)
    else:
        assert campaign_sha256 is not None
        verify_candidate(source, campaign, campaign_sha256, expected)
        manifest = _json(source / "manifest.json")
        plan = read_plan(campaign)
        identity = checkpoint_id(fingerprint(plan), read_runtime(campaign))
        if file_hash(source / "support.csv") != manifest["files"]["support.csv"]:
            raise ValueError("Support records changed")
        with (source / "support.csv").open(encoding="utf-8", newline="") as f:
            support = {
                (r["case"], int(r["block"])): r
                for r in csv.DictReader(f)
                if r["window"] == "post"
            }
        meta = dict(
            profile=plan["profile"],
            mode=manifest["mode"],
            candidate_sha256=manifest["candidate_sha256"],
            source_sha256=expected,
            campaign_sha256=campaign_sha256,
            baseline_revision=plan["revision"],
            baseline_sha256=plan["source_hash"],
            settings=plan["settings"],
            seed=SEED,
            bootstrap_seed=plan["boot_seed"],
            blocks=BLOCKS,
            methods=["Candidate", *manifest["controls"]],
        )
        cases = (
            _panel_case(source, campaign, manifest, identity, support, k)
            for k in PRIMARY
        )
    if file_hash(source / "manifest.json") != expected:
        raise ValueError("Manifest changed during verification")
    return meta, cases
