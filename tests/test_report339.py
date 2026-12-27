"""The new comparison must reject unpaired artifacts and missing browser draws."""

from copy import deepcopy
from importlib import import_module
import json
from pathlib import Path

import pytest

pytest.importorskip("numba")
audit = import_module("scripts.report339")


def test_native_pair_requires_distinct_engines_and_same_dependencies():
    old = dict(
        name="guarded-subspace-244-v1",
        reasons=list(audit.CONTROL),
        kernels={"id": "233"},
    )
    new = dict(
        name="portable-subspace-337-v1",
        reasons=list(audit.REASONS),
        kernels={"id": "233"},
        solver_sha256="a" * 64,
    )
    left = dict(
        workers=12,
        protocol="p",
        baseline_sha256="base",
        historical_failures=2,
        timings_sha256="t",
        audited_timings_sha256="t",
        runtime={"optional_backend": old},
    )
    right = deepcopy(left)
    right["runtime"]["optional_backend"] = new
    audit.check_portable(left, right)
    for updated in (
        {"workers": 1},
        {"protocol": "other"},
        {"timings_sha256": "wrong"},
        {"runtime": left["runtime"]},
        {"historical_failures": 0},
    ):
        with pytest.raises(ValueError, match="isolate"):
            audit.check_portable(left, {**right, **updated})
    new["kernels"]["id"] = "wrong"
    with pytest.raises(ValueError, match="isolate"):
        audit.check_portable(left, right)


def test_browser_schedule_and_hashes_cannot_be_replaced(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "PRIMARY", ("F01",))
    monkeypatch.setattr(audit, "CONDITIONS", ("F01", "N03"))
    monkeypatch.setattr(audit, "BLOCKS", 1)
    binary = tmp_path / "core.wasm"
    binary.write_bytes(b"probe")
    manifest = tmp_path / "inputs.json"
    manifest.write_text(
        json.dumps(
            dict(
                schema="subspace338-v1",
                baseline="base",
                primary=["F01"],
                methods=list(audit.METHODS),
                files=[
                    dict(
                        block=0,
                        records=[
                            dict(case=c, n=8001, input=c) for c in audit.CONDITIONS
                        ],
                    ),
                ],
            ),
        ),
    )
    wrapper = Path(audit.__file__).resolve().parents[1] / "web/panel/wasm338.js"
    report = tmp_path / "results.json"
    rows = [
        dict(
            case=c,
            block=0,
            method=m,
            n=8001,
            input=c,
            counts=[7200, 801, 0, 0, 0],
            valid=7800,
            ms=1,
            ratio=0,
            maxHz=0,
            changed=int(c == "N03"),
            outside=0,
            ambiguous=0,
        )
        for c in audit.CONDITIONS
        for m in audit.METHODS
    ]

    def run(data):
        report.write_text(
            json.dumps(
                dict(
                    schema="subspace338-v1",
                    baseline="base",
                    workers=1,
                    external_requests=0,
                    init_ms=1,
                    wall_s=2,
                    wasm=audit.file_sha(binary),
                    manifest=audit.file_sha(manifest),
                    wrapper=audit.file_sha(wrapper),
                    rows=data,
                ),
            ),
        )
        return audit.check_browser(report, manifest, binary, "base")

    assert run(rows)["controls"][0]["affected"] == 1
    for invalid in (
        rows[:-1],
        [*rows, rows[0]],
        [{**rows[0], "changed": 1}, *rows[1:]],
        [{**rows[0], "input": "other"}, *rows[1:]],
        [{**rows[0], "ms": -1}, *rows[1:]],
    ):
        with pytest.raises(ValueError):
            run(invalid)
    binary.write_bytes(b"changed")
    with pytest.raises(ValueError, match="Changed browser"):
        audit.check_browser(report, manifest, binary, "base")
