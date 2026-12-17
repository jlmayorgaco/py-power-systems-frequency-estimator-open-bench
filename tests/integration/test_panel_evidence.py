"""Lightweight integration of checkpoints, CLI and reporting without paper-P03."""

import json
import shutil

import numpy as np
import pytest
from typer.testing import CliRunner

from openfreqbench.application import panel_protocol
from openfreqbench.application.panel_signals import generate
from openfreqbench.cli.app import app
from openfreqbench.io import panel as io
from openfreqbench.runners import panel as engine


class _Constant:
    def estimate(self, t, v):
        return np.full_like(t, 60.0)


class _Broken:
    def estimate(self, t, v):
        raise ArithmeticError("trial detail")


@pytest.fixture
def record(tmp_path, monkeypatch):
    specs = [{"estimator": name} for name in engine.MODULES]
    monkeypatch.setattr(panel_protocol, "SETTINGS_HASH", engine.fingerprint(specs))
    monkeypatch.setattr(engine, "_classes", [(_Constant, {})] * 16)
    doc = engine.plan(specs)
    (tmp_path / "plan.json").write_text(json.dumps(doc))
    runtime = {
        "python": "3",
        "machine": "test",
        "system": "test",
        "libraries": [],
        "versions": dict.fromkeys(
            ["numpy", "scipy", "numba", "llvmlite", "threadpoolctl"],
            "test",
        ),
    }
    (tmp_path / "runtime.json").write_text(json.dumps(runtime))
    (tmp_path / "traces").mkdir()
    job = (str(tmp_path), 2, "H01", engine.fingerprint(doc))
    engine._run(job)
    return job


def test_resume_verifies_identity_even_with_copied_checksum(
    record,
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(engine, "_classes", [(_Broken, {})] * 16)
    assert engine._run(record) == "H01-02.npz"
    assert not any(io.read_record(tmp_path, "H01", 2, record[-1]).failures)
    for ext in ("npz", "sha256"):
        directory = tmp_path / "traces"
        shutil.copyfile(directory / f"H01-02.{ext}", directory / f"H02-02.{ext}")
    with pytest.raises(ValueError, match="case"):
        engine._run((str(tmp_path), 2, "H02", record[-1]))
    with pytest.raises(ValueError, match="checksum"):
        engine._run((*record[:3], "0" * 64))


@pytest.mark.parametrize(
    "member",
    ["voltage", "time", "reference", "predictions", "failures", "phase", "protocol"],
)
def test_rehash_is_insufficient_to_change_trial(record, tmp_path, member):
    path = tmp_path / "traces" / "H01-02.npz"
    with np.load(path) as archive:
        data = dict(archive)
    if member == "failures":
        data[member] = np.array(["fail"] * 16)
    elif member == "protocol":
        data[member] = "unregistered"
    else:
        data[member].flat[0] = np.inf
    np.savez(path, **data)
    path.with_suffix(".sha256").write_text(record[-1] + " " + engine.file_sha(path))
    with pytest.raises(ValueError, match=member + "|status"):
        engine._run(record)


def test_failures_retained_and_plan_checked_via_cli(tmp_path, record, monkeypatch):
    monkeypatch.setattr(engine, "_classes", [(_Broken, {})] + [(_Constant, {})] * 15)
    engine._run((str(tmp_path), 1, "H02", record[-1]))
    result = io.read_record(tmp_path, "H02", 1, record[-1])
    assert (
        result.failures[0] == "ArithmeticError"
        and np.isnan(result.predictions[0]).all()
    )
    runner = CliRunner()
    invocation = ["panel", "verify", str(tmp_path)]
    incomplete = runner.invoke(app, invocation)
    assert incomplete.exit_code == 1 and "2700" in incomplete.output
    plan = io.read_plan(tmp_path)
    plan["seed"] += 1
    (tmp_path / "plan.json").write_text(json.dumps(plan))
    invalid = runner.invoke(app, invocation)
    assert invalid.exit_code == 1 and "plan" in invalid.output
    output = tmp_path / "report"
    failed = runner.invoke(app, ["panel", "report", str(tmp_path), "-o", str(output)])
    assert failed.exit_code == 1 and not output.exists()


def test_source_and_optional_dependencies_fail_before_creating_output(
    tmp_path,
    monkeypatch,
):
    with pytest.raises(ValueError, match="checkout"):
        engine.source(tmp_path, tmp_path)

    def missing(name):
        raise ImportError(name)

    monkeypatch.setattr(engine.importlib, "import_module", missing)
    with pytest.raises(ValueError, match="panel"):
        engine.run_panel(tmp_path, tmp_path / "bad")
    assert not (tmp_path / "bad").exists()


def test_cached_state_branches_start_from_identical_prefix(monkeypatch):
    calls = []

    class Accumulator:
        def estimate(self, t, v):
            calls.append(len(t))
            self.acc = 0.0
            return self.step_vectorized(v)

        def step_vectorized(self, v):
            result = np.cumsum(np.r_[self.acc, v])[1:]
            self.acc = result[-1]
            return result

    monkeypatch.setattr(engine, "_prefix", {})
    for case, block in (("F01", 0), ("F34", 0), ("F36", 1), ("H01", 1)):
        t, v, _, _ = generate(case, block)
        y = engine._predict(engine.MODULES.index("prony"), Accumulator, {}, t, v)
        np.testing.assert_array_equal(y, np.cumsum(v))
    assert calls == [3000, 3000, 6001]


def test_new_checkpoints_bind_runtime_and_runner(tmp_path, record):
    runtime = io.read_runtime(tmp_path)
    profile = record[-1]
    assert panel_protocol.checkpoint_id(profile, runtime) == profile
    runtime["adapter_sha256"] = "a" * 64
    frozen = panel_protocol.checkpoint_id(profile, runtime)
    assert frozen != profile
    engine._run((str(tmp_path), 0, "H01", frozen))
    assert io.read_record(tmp_path, "H01", 0, frozen).case == "H01"
    for field in ("python", "adapter_sha256"):
        altered = panel_protocol.checkpoint_id(profile, {**runtime, field: "changed"})
        with pytest.raises(ValueError, match="checksum"):
            engine._run((str(tmp_path), 0, "H01", altered))
    (tmp_path / "runtime.json").unlink()
    with pytest.raises(ValueError, match="provenance"):
        io.read_runtime(tmp_path)


def test_candidate_rejects_empty_digest_and_record_swap(tmp_path, record, monkeypatch):
    from openfreqbench.runners import panel_candidate as cmp

    method, output = tmp_path / "method.py", tmp_path / "candidate"
    monkeypatch.setattr(
        cmp,
        "load_method",
        lambda _: pytest.fail("Ran before verification"),
    )
    with pytest.raises(ValueError, match="SHA-256"):
        cmp.compare_candidate(method, tmp_path, output, "")
    assert not output.exists()
    seen = {"F01-00": "expected"}
    digest = engine.fingerprint([record[-1], io.read_runtime(tmp_path), seen])
    monkeypatch.setattr(cmp, "verified_inventory", lambda *_: (digest, 0, seen))
    monkeypatch.setattr(cmp, "load_method", lambda _: object())
    engine._run((str(tmp_path), 0, "F01", record[-1]))
    with pytest.raises(ValueError, match="changed after"):
        cmp.compare_candidate(method, tmp_path, output, digest)
    assert not output.exists()


def test_retained_method_failures_have_distinct_cli_status(tmp_path, monkeypatch):
    from openfreqbench.cli.commands import panel as command

    monkeypatch.setattr(command, "verify_panel", lambda *_: ("a" * 64, 2))
    result = CliRunner().invoke(app, ["panel", "verify", str(tmp_path)])
    assert result.exit_code == 3
    assert "2 failed predictions retained" in result.output
    assert "Panel error" not in result.output


def test_failure_examples_keep_case_and_block_and_limit_display(tmp_path):
    from openfreqbench.reports.panel import _failure_examples

    (tmp_path / "scores.csv").write_text(
        "estimator,case,block,failure,post\n"
        "m1,F01,3,,14\n" + "".join(f"m2,N02,{b},ValueError,\n" for b in range(12)),
        encoding="utf-8",
    )
    rows = _failure_examples(tmp_path)
    assert len(rows) == 8
    assert rows[0] == dict(estimator="m2", case="N02", block="0", failure="ValueError")
    assert rows[-1]["block"] == "7"
