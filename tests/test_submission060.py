"""Offline validation of the compact, always-unverified web issue summary."""

from __future__ import annotations

import json

import pytest
from scripts import validate_submission as v


def lab_summary() -> dict:
    return {
        "schema": "ofb-submission-v1",
        "status": "unverified",
        "protocol": "241-v1",
        "scope": "one-condition",
        "engine": "a" * 64,
        "scenario": "ramp",
        "conditions": 1,
        "blocks_per_condition": 10,
        "method": "EKF_Freq",
        "compared": ["ZeroCrossing", "EKF_Freq"],
        "eligible_blocks": 9,
        "withheld_blocks": 1,
        "failed_evaluations": 0,
        "mean_block_rmse_hz": 0.012,
        "license": "CC0-1.0",
        "unique_inputs": None,
    }


def web_summary(protocol="panel-web-v1") -> dict:
    if protocol == "panel-web-v1":
        methods = list(v.PANEL_METHODS)
        scenario = "F01"
        conditions = 40
    else:
        methods = sorted(v.registry_methods())[:2]
        scenario = sorted(v.registry_scenarios())[0]
        conditions = len(v.registry_scenarios())
    return {
        "schema": "ofb-submission-v1",
        "status": "unverified",
        "protocol": protocol,
        "scope": "one-condition",
        "engine": "b" * 64,
        "scenario": scenario,
        "conditions": conditions,
        "blocks_per_condition": 10,
        "method": methods[0],
        "compared": methods,
        "eligible_blocks": 10 if protocol == "registry-web-v1" else 8,
        "withheld_blocks": 0 if protocol == "registry-web-v1" else 2,
        **({"minimum_shared_fraction": 0.95} if protocol == "registry-web-v1" else {}),
        "failed_evaluations": 0 if protocol == "registry-web-v1" else 1,
        "mean_block_rmse_hz": 0.01,
        "license": "CC-BY-4.0",
        "unique_inputs": 10,
    }


def test_valid_raw_and_github_fenced_body_are_schema_only():
    obj = lab_summary()
    raw = json.dumps(obj).encode()
    assert v.validate(v.decode(raw)) == obj
    body = "Public summary for review.\n\n```json\n" + raw.decode() + "\n```"
    assert v.validate(v.decode(body)) == obj


@pytest.mark.parametrize(
    "body",
    [
        '{"x":1,"x":2}',
        '{"x":NaN}',
        '{"x":Infinity}',
        '{"x":1e999}',
        "```json\n{}\n```\n```json\n{}\n```",
        "```python\n{}\n```",
    ],
)
def test_rejects_ambiguous_or_nonfinite_wire_json(body):
    with pytest.raises(ValueError):
        v.decode(body)


def test_rejects_oversized_input():
    with pytest.raises(ValueError, match="16 KiB"):
        v.decode(b" " * (v.MAX_BYTES + 1))


@pytest.mark.parametrize(
    "change",
    [
        {"status": "verified"},
        {"scope": "multi-condition"},
        {"conditions": True},
        {"blocks_per_condition": 10.0},
        {"eligible_blocks": False},
        {"withheld_blocks": 0},
        {"failed_evaluations": True},
        {"mean_block_rmse_hz": True},
        {"mean_block_rmse_hz": float("inf")},
        {"license": "MIT"},
        {"unique_inputs": 1},
        {"extra": "unexpected"},
    ],
)
def test_241_summary_rejects_forged_status_and_bad_fields(change):
    with pytest.raises(ValueError):
        v.validate({**lab_summary(), **change})


def test_241_candidate_hash_and_constant_spec_are_mode_bound():
    wasm = lab_summary()
    wasm["compared"] = [*v.LAB_CONTROLS, "Wasm-v1"]
    wasm["method"] = "Wasm-v1"
    wasm["candidate"] = "c" * 64
    assert v.validate(wasm)["candidate"] == "c" * 64
    for bad in (None, "g" * 64, {"hz": 60, "delay": 0}):
        with pytest.raises(ValueError):
            v.validate({**wasm, "candidate": bad})

    constant = {
        **lab_summary(),
        "compared": [*v.LAB_CONTROLS, "Constant"],
        "method": "Constant",
        "candidate": {"delay": 800, "hz": 40.0},
    }
    assert v.validate(constant)["candidate"]["delay"] == 800
    for spec in (
        {"delay": True, "hz": 60.0},
        {"delay": 801, "hz": 60.0},
        {"delay": 0.0, "hz": 60.0},
        {"delay": 0, "hz": float("nan")},
        {"delay": 0, "hz": 60.0, "other": 1},
    ):
        with pytest.raises(ValueError):
            v.validate({**constant, "candidate": spec})
    with pytest.raises(ValueError, match="omit candidate"):
        v.validate({**lab_summary(), "candidate": None})


def test_panel_and_registry_method_allowlists_and_counts():
    assert v.validate(web_summary())
    assert v.validate(web_summary("registry-web-v1"))
    panel = web_summary()
    panel["compared"][-1] = "unknown"
    with pytest.raises(ValueError, match="fixed 16-method order"):
        v.validate(panel)
    registry = web_summary("registry-web-v1")
    for fraction in (0.94999, 1.01, False, float("nan")):
        with pytest.raises(ValueError, match="95% shared support"):
            v.validate({**registry, "minimum_shared_fraction": fraction})
    with pytest.raises(ValueError, match="95% shared support"):
        v.validate({**registry, "eligible_blocks": 9, "withheld_blocks": 1})
    registry["compared"][-1] = "unknown"
    with pytest.raises(ValueError, match="unknown registry method"):
        v.validate(registry)
    extension = web_summary()
    extension.update(method="Wasm-v1", candidate="2" * 64)
    extension["compared"].append("Wasm-v1")
    assert v.validate(extension)
    with pytest.raises(ValueError, match="candidate hash"):
        v.validate({**extension, "candidate": "not-a-digest"})
    bad_counts = web_summary()
    bad_counts["failed_evaluations"] = 161
    with pytest.raises(ValueError, match="exceed panel work"):
        v.validate(bad_counts)
    with pytest.raises(ValueError, match="withhold"):
        v.validate({**web_summary(), "failed_evaluations": 33})


@pytest.mark.parametrize("protocol", ["241-v1", "panel-web-v1", "registry-web-v1"])
def test_site_engine_check_is_protocol_specific(tmp_path, protocol):
    report = lab_summary() if protocol == "241-v1" else web_summary(protocol)
    site = tmp_path / "site"
    site.mkdir()
    manifest = {
        "modules": {"portable": {"sha256": report["engine"]}},
        "studies": {protocol: report["engine"]},
    }
    (site / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    v.validate_site(report, site)
    (site / "manifest.json").write_text(
        json.dumps(
            {
                "modules": {"portable": {"sha256": "f" * 64}},
                "studies": {protocol: "f" * 64},
            },
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="engine hash"):
        v.validate_site(report, site)


def test_cli_labels_validation_without_verification(tmp_path, capsys):
    source = tmp_path / "issue-body.md"
    source.write_text(
        "```json\n" + json.dumps(lab_summary()) + "\n```",
        encoding="utf-8",
    )
    assert v.main([str(source)]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["verification"] == "schema-only"
    assert output["independently_verified"] is False
