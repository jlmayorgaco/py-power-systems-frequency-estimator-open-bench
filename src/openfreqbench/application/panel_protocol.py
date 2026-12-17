"""Frozen method identities and the portable paired protocol."""

from __future__ import annotations

from dataclasses import asdict
import hashlib
import json
from pathlib import Path
from typing import Any

from openfreqbench.application.panel_signals import BLOCKS, CONDITIONS, FS, SEED

REV = "1f0a249989574fd7be402192597ed5a9b46ab220"
MODULES = [
    "ekf",
    "esprit",
    "ipdft",
    "koopman",
    "lkf2",
    "pll",
    "prony",
    "ra_ekf",
    "rls",
    "sogi_fll",
    "sogi_pll",
    "tft",
    "tkeo",
    "type3_sogi_pll",
    "ukf",
    "zcd",
]
SETTINGS_HASH = "8f547b41f5a613cf20185905bc3a4c61fd0b73fc031fc442c201642c910d4041"
SOURCE_HASH = "e32e0778f27a74f53929cc825ac820bcc346e1930414bf952d18390d089e1944"


def fingerprint(data: Any) -> str:
    return hashlib.sha256(
        json.dumps(
            data,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode(),
    ).hexdigest()


def file_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def plan(specs: list[dict[str, Any]]) -> dict[str, Any]:
    if fingerprint(specs) != SETTINGS_HASH:
        raise ValueError("Changed method settings")
    return dict(
        profile="paired-209-v1",
        revision=REV,
        source_hash=SOURCE_HASH,
        modules=MODULES,
        settings=specs,
        fs_hz=FS,
        nominal_hz=60,
        seed=SEED,
        blocks=BLOCKS,
        conditions={k: asdict(v) for k, v in CONDITIONS.items()},
        observation="phase A unit peak",
        reference="regular phase derivative, right-continuous",
        time="no shift",
        noise="nominal unit sine rms",
        report_fps=[50, 100],
        boot_seed=2092026,
        resamples=10000,
        min_shared=0.95,
    )


def checkpoint_id(profile: str, runtime: dict[str, Any]) -> str:
    """Bind new traces to the runner. The first 209-v1 pilot is read-only."""
    if "adapter_sha256" not in runtime:
        return profile
    return fingerprint([profile, runtime])
