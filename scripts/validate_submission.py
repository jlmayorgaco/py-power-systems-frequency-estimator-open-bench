"""Validate an unverified browser summary offline. No result is independently verified."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

MAX_BYTES = 16 * 1024
LICENSES = {"CC-BY-4.0", "CC0-1.0"}
PANEL_METHODS = (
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
)
LAB_CONTROLS = ("ZeroCrossing", "EKF_Freq")
PROTOCOLS = {"241-v1", "panel-web-v1", "registry-web-v1"}
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
FENCE = re.compile(r"```json[ \t]*\r?\n(.*?)\r?\n```", re.DOTALL)


def _finite(value: Any) -> bool:
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _float(raw: str) -> float:
    value = float(raw)
    if not math.isfinite(value):
        raise ValueError("non-finite JSON number")
    return value


def decode(raw: bytes | str) -> dict[str, Any]:
    """Read raw summary JSON or the one JSON fence used by the issue body."""
    if isinstance(raw, bytes):
        if len(raw) > MAX_BYTES:
            raise ValueError("submission exceeds 16 KiB")
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("submission must be UTF-8") from exc
    elif isinstance(raw, str):
        if len(raw.encode("utf-8")) > MAX_BYTES:
            raise ValueError("submission exceeds 16 KiB")
        text = raw
    else:
        raise ValueError("submission must be text")
    stripped = text.strip()
    if not stripped.startswith("{"):
        matches = list(FENCE.finditer(text))
        if len(matches) != 1 or text.count("```") != 2:
            raise ValueError("expected exactly one fenced JSON object")
        stripped = matches[0].group(1).strip()
    try:
        data = json.loads(
            stripped,
            object_pairs_hook=_pairs,
            parse_constant=lambda value: (_ for _ in ()).throw(
                ValueError(f"non-finite JSON number: {value}"),
            ),
            parse_float=_float,
        )
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError("invalid submission JSON") from exc
    if not isinstance(data, dict):
        raise ValueError("submission must be one JSON object")
    return data


def registry_methods() -> frozenset[str]:
    """Read the frozen registry IDs from the same catalog used by the browser build."""
    path = (
        Path(__file__).resolve().parents[1]
        / "docs"
        / "next"
        / "protocols"
        / "catalog238.json"
    )
    profile = json.loads(path.read_text(encoding="utf-8"))
    return frozenset(profile["methods"])


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def validate(data: dict[str, Any]) -> dict[str, Any]:
    base = {
        "schema",
        "status",
        "protocol",
        "scope",
        "engine",
        "scenario",
        "conditions",
        "blocks_per_condition",
        "method",
        "compared",
        "eligible_blocks",
        "withheld_blocks",
        "failed_evaluations",
        "mean_block_rmse_hz",
        "license",
        "unique_inputs",
    }
    _require(data.get("schema") == "ofb-submission-v1", "unknown submission schema")
    _require(data.get("status") == "unverified", "submission status must be unverified")
    protocol = data.get("protocol")
    _require(
        isinstance(protocol, str) and protocol in PROTOCOLS,
        "unsupported protocol",
    )
    if protocol == "registry-web-v1":
        base.add("minimum_shared_fraction")
    expected_fields = set(data)
    _require(
        expected_fields == base
        or (
            protocol in {"241-v1", "panel-web-v1"}
            and expected_fields == base | {"candidate"}
        ),
        "unexpected or missing submission fields",
    )
    _require(data["scope"] == "one-condition", "unsupported scope")
    _require(
        isinstance(data["engine"], str) and HEX64.fullmatch(data["engine"]) is not None,
        "engine must be a lowercase SHA-256",
    )
    _require(
        isinstance(data["scenario"], str)
        and TOKEN.fullmatch(data["scenario"]) is not None,
        "invalid scenario",
    )
    for key in (
        "conditions",
        "blocks_per_condition",
        "eligible_blocks",
        "withheld_blocks",
        "failed_evaluations",
    ):
        _require(type(data[key]) is int, f"{key} must be an integer")
    conditions = data["conditions"]
    blocks = data["blocks_per_condition"]
    eligible = data["eligible_blocks"]
    withheld = data["withheld_blocks"]
    failures = data["failed_evaluations"]
    _require(1 <= conditions <= 10000, "invalid planned condition count")
    _require(1 <= blocks <= 10000, "invalid blocks per condition")
    _require(
        1 <= eligible <= blocks and withheld == blocks - eligible,
        "eligible and withheld block counts do not add up",
    )
    _require(0 <= failures <= blocks * 64, "invalid failed evaluation count")
    _require(
        _finite(data["mean_block_rmse_hz"]) and data["mean_block_rmse_hz"] >= 0,
        "mean block RMSE must be finite and nonnegative",
    )
    _require(
        isinstance(data["license"], str) and data["license"] in LICENSES,
        "unsupported result license",
    )
    method = data["method"]
    compared = data["compared"]
    _require(isinstance(method, str), "method must be a string")
    _require(
        isinstance(compared, list)
        and compared
        and all(isinstance(x, str) for x in compared),
        "compared must be a nonempty string list",
    )
    _require(
        len(compared) == len(set(compared)) and method in compared,
        "methods must be unique and include the selected method",
    )

    if protocol == "241-v1":
        _require(
            data["scenario"] in {"ramp", "jump", "sag"} and conditions == 1,
            "241-v1 requires one ramp, jump, or sag condition",
        )
        _require(blocks in {1, 10, 60, 120}, "invalid 241-v1 block count")
        _require(data["unique_inputs"] is None, "241-v1 unique_inputs must be null")
        _require(failures == 0, "241-v1 failed_evaluations must be zero")
        _require(
            compared[:2] == list(LAB_CONTROLS) and len(compared) in (2, 3),
            "invalid 241-v1 comparison methods",
        )
        if len(compared) == 2:
            _require("candidate" not in data, "control-only 241-v1 must omit candidate")
        elif compared[2] == "Wasm-v1":
            candidate = data.get("candidate")
            _require(
                isinstance(candidate, str) and HEX64.fullmatch(candidate) is not None,
                "Wasm-v1 requires a candidate SHA-256",
            )
        elif compared[2] == "Constant":
            candidate = data.get("candidate")
            _require(
                isinstance(candidate, dict) and set(candidate) == {"delay", "hz"},
                "Constant requires exactly a delay/hz candidate spec",
            )
            _require(
                type(candidate["delay"]) is int and 0 <= candidate["delay"] <= 800,
                "invalid Constant delay",
            )
            _require(
                _finite(candidate["hz"]) and 40 <= candidate["hz"] <= 80,
                "invalid Constant frequency",
            )
        else:
            raise ValueError("invalid 241-v1 candidate method")
    elif protocol == "panel-web-v1":
        _require(
            re.fullmatch(r"F(?:0[1-9]|[1-3][0-9]|40)", data["scenario"]) is not None,
            "invalid panel-web-v1 condition",
        )
        _require(
            conditions in (1, 40) and blocks in (1, 10, 60),
            "invalid panel-web-v1 planned condition count",
        )
        _require(
            type(data["unique_inputs"]) is int and 1 <= data["unique_inputs"] <= blocks,
            "unique_inputs must be between 1 and blocks per condition",
        )
        _require(
            tuple(compared)
            == PANEL_METHODS + (("Wasm-v1",) if "candidate" in data else ()),
            "panel method list differs from the fixed 16-method order",
        )
        _require(
            failures <= blocks * len(compared),
            "failed evaluations exceed panel work",
        )
        _require(
            failures <= withheld * len(compared),
            "failed methods must withhold the block",
        )
        if "candidate" in data:
            _require(
                isinstance(data["candidate"], str)
                and HEX64.fullmatch(data["candidate"]) is not None,
                "invalid candidate hash",
            )
    else:
        _require(data["scenario"] in registry_scenarios(), "unknown registry scenario")
        fraction = data["minimum_shared_fraction"]
        _require(
            _finite(fraction) and 0.95 <= fraction <= 1 and withheld == 0,
            "registry reports require 95% shared support in every block",
        )
        _require(
            type(data["unique_inputs"]) is int and 1 <= data["unique_inputs"] <= blocks,
            "unique_inputs must be between 1 and blocks per condition",
        )
        _require(set(compared) <= registry_methods(), "unknown registry method")
        _require(
            "PI_GRU" not in compared and method != "Baseline_Passthrough",
            "diagnostic control",
        )
        _require(
            conditions in (1, 27) and blocks in (1, 10, 60),
            "invalid registry plan",
        )
        canonical_order = {name: i for i, name in enumerate(sorted(registry_methods()))}
        _require(
            [canonical_order[name] for name in compared]
            == sorted(canonical_order[name] for name in compared),
            "registry methods must follow catalog order",
        )
        _require(
            failures == 0,
            "complete registry summaries must have zero failed evaluations",
        )
    return data


def registry_scenarios() -> frozenset[str]:
    path = (
        Path(__file__).resolve().parents[1]
        / "docs"
        / "next"
        / "protocols"
        / "catalog238.json"
    )
    profile = json.loads(path.read_text(encoding="utf-8"))
    return frozenset(profile["scenarios"]) - {"G4_E18_Chamorro_Event"}


def validate_site(data: dict[str, Any], site: Path) -> None:
    manifest_path = site / "manifest.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError("site manifest is missing or unsafe")
    if manifest_path.stat().st_size > MAX_BYTES * 64:
        raise ValueError("site manifest is oversized")
    with manifest_path.open("rb") as stream:
        raw = stream.read(MAX_BYTES * 64 + 1)
    if len(raw) > MAX_BYTES * 64:
        raise ValueError("site manifest is oversized")
    manifest = json.loads(raw, object_pairs_hook=_pairs, parse_float=_float)
    if data["protocol"] == "241-v1":
        expected = manifest.get("modules", {}).get("portable", {}).get("sha256")
    else:
        expected = manifest.get("studies", {}).get(data["protocol"])
    if expected != data["engine"]:
        raise ValueError("engine hash does not match this site manifest")


def load_file(path: Path) -> dict[str, Any]:
    if path.is_symlink() or not path.is_file():
        raise ValueError("submission must be a regular local file")
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("submission exceeds 16 KiB")
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("submission exceeds 16 KiB")
    return decode(raw)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument(
        "--site",
        type=Path,
        help="built site directory with manifest.json",
    )
    args = parser.parse_args(argv)
    try:
        report = validate(load_file(args.file))
        if args.site is not None:
            validate_site(report, args.site)
        print(
            json.dumps(
                {
                    "schema_valid": True,
                    "verification": "schema-only",
                    "independently_verified": False,
                    "submission": report,
                },
                indent=2,
                allow_nan=False,
            ),
        )
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.exit(2, f"Submission rejected: {exc}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
