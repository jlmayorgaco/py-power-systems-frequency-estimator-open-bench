"""Exercise the #275 schedule and the real prefix cache without loading P03."""

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest
from scripts import prony_prefix275 as replay

from openfreqbench.application.panel_protocol import MODULES
from openfreqbench.application.panel_signals import CONDITIONS, EVENT
from openfreqbench.io.panel import Record

PRONY = MODULES.index("prony")


def test_209_schedule_keeps_each_case_once_and_preserves_group_order():
    # One synthetic block. F29 and F35 have the same pre-event noise level.
    cases = list(CONDITIONS)
    separate = ["F26", "F28", "F29", "F35", "F30", "N01", "N02", "N03", "H01", "H02"]
    expected = [case for case in cases if case not in separate] + separate
    assert replay.schedule(0, cases) == expected
    assert cases == list(CONDITIONS)


def test_only_identical_long_prefix_bytes_can_group():
    calls = []

    def generate(name, block):
        calls.append((name, block))
        n = 6001 if name.startswith("short") else 8001
        t = np.arange(n) / 10_000
        v = np.zeros(n)
        if name == "negative_zero":
            v[EVENT - 1] = -0.0
        if name == "time":
            t[EVENT - 1] = np.nextafter(t[EVENT - 1], np.inf)
        if name == "tail":
            v[EVENT:] = 123.0
        return t, v, None, None

    cases = ["base", "short1", "negative_zero", "time", "short2", "tail"]
    assert replay.schedule(7, cases, generate) == [
        "base",
        "tail",
        "short1",
        "negative_zero",
        "time",
        "short2",
    ]
    assert calls == [(case, 7) for case in cases]


@pytest.mark.parametrize("voltage", [np.zeros(8001, dtype=np.float32), np.zeros(8000)])
def test_invalid_observations_are_rejected_before_grouping(voltage):
    def malformed(name, block):
        return np.zeros(8001), voltage, None, None

    with pytest.raises(ValueError, match="float64"):
        replay.schedule(0, ["bad"], malformed)


def test_each_block_rebuilds_one_prefix_and_branches_from_independent_state(
    monkeypatch,
):
    starts = []
    calls = []
    monkeypatch.setattr(replay.panel, "_prefix", {})

    class Accumulator:
        def estimate(self, t, voltage):
            starts.append(len(voltage))
            self.total = 0.0
            return self.step_vectorized(voltage)

        def step_vectorized(self, voltage):
            values = self.total + voltage.cumsum()
            self.total = values[-1]
            return values

    def generate(name, block):
        v = np.ones(6001 if name == "short" else 8001)
        # Identical prefixes across both blocks, distinct suffixes per branch.
        v[EVENT:] = block if name == "a" else -block
        return np.arange(len(v)) / 10_000, v, None, None

    schedule = replay.schedule
    monkeypatch.setattr(
        replay,
        "schedule",
        lambda b, cases: schedule(b, cases, generate),
    )

    def execute(job):
        calls.append(job)
        _, block, case, _ = job
        t, x, _, _ = generate(case, block)
        prediction = replay.panel._predict(PRONY, Accumulator, {}, t, x)
        np.testing.assert_array_equal(prediction, x.cumsum())
        return case

    monkeypatch.setattr(replay.profiler, "execute", execute)
    for block in (3, 4):
        job = ("output", block, "checkpoint", ["a", "short", "b"])
        actual, planning, rows = replay.execute_block(job)
        assert actual == block
        assert planning >= 0
        assert rows == ["a", "b", "short"]
        assert calls[-3:] == [("output", block, name, "checkpoint") for name in rows]
    assert starts == [3000, 6001, 3000, 6001]


@pytest.fixture
def record():
    predictions = np.full((len(MODULES), 4), 60.0)
    predictions[PRONY, 0] = np.nan
    predictions[MODULES.index("esprit")] = np.nan
    return Record(
        case="N03",
        block=14,
        time=np.arange(4) / 10_000,
        voltage=np.ones(4),
        reference=np.full(4, 60.0),
        phase=0.0,
        predictions=predictions,
        failures=tuple("ValueError" if m == "esprit" else "" for m in MODULES),
        input_sha256="input",
        trace_sha256="trace",
    )


def test_pair_reports_exact_prony_separately_from_panel_tolerance(record):
    candidate = record.predictions.copy()
    candidate[0, 1] += 1.5e-8
    result = replay.validate_pair(record, replace(record, predictions=candidate))
    assert result["prony_valid"] == 3
    assert result["prony_identical"] is True
    assert result["max_error_hz"] == pytest.approx(1.5e-8, abs=1e-14)
    candidate[PRONY, 2] += 1.5e-8
    result = replay.validate_pair(record, replace(record, predictions=candidate))
    assert result["prony_identical"] is False


@pytest.mark.parametrize("method", ["prony", "ekf"])
@pytest.mark.parametrize("value", [np.nan, 60 + 1.7e-8])
def test_pair_checks_masks_and_tolerances_for_every_method(record, method, value):
    candidate = record.predictions.copy()
    candidate[MODULES.index(method), 1] = value
    with pytest.raises(ValueError, match=r"mask|tolerances"):
        replay.validate_pair(record, replace(record, predictions=candidate))


def test_pair_rejects_changed_failure_even_with_unchanged_nan_mask(record):
    failures = tuple("LinAlgError" if code else "" for code in record.failures)
    with pytest.raises(ValueError, match="failure"):
        replay.validate_pair(record, replace(record, failures=failures))
    with pytest.raises(ValueError, match="Input"):
        replay.validate_pair(record, replace(record, input_sha256="other"))
    with pytest.raises(ValueError, match="Dimension"):
        replay.validate_pair(
            record,
            replace(record, predictions=record.predictions[:, :1]),
        )


def test_input_inventory_change_stops_before_worker_start(monkeypatch, tmp_path):
    args = SimpleNamespace(
        output=tmp_path / "run",
        baseline=tmp_path,
        expected_sha256="a" * 64,
    )
    runtime = {"version": 1}
    hashes = {"F34-00": "original"}
    digest = replay.fingerprint([replay.fingerprint({}), runtime, hashes])
    monkeypatch.setattr(replay, "verified_inventory", lambda *_: (digest, 0, hashes))
    monkeypatch.setattr(replay, "read_plan", lambda _: {})
    monkeypatch.setattr(replay, "read_runtime", lambda _: {"version": 2})
    with pytest.raises(ValueError, match="metadata changed"):
        replay.run(args)
    assert not (args.output / "campaign").exists()


def test_absent_prony_does_not_gain_valid_samples(record):
    y = record.predictions.copy()
    y[PRONY] = np.nan
    codes = list(record.failures)
    codes[PRONY] = "unavailable"
    absent = replace(record, predictions=y, failures=tuple(codes))
    result = replay.validate_pair(absent, absent)
    assert result["prony_valid"] == 0
    assert result["max_error_hz"] == 0.0
    fabricated = y.copy()
    fabricated[PRONY, -1] = 60.0
    with pytest.raises(ValueError, match="mask"):
        replay.validate_pair(absent, replace(absent, predictions=fabricated))


def test_worker_failure_does_not_return_a_partial_block(monkeypatch):
    seen = []
    monkeypatch.setattr(replay.panel, "_prefix", {})
    monkeypatch.setattr(replay, "schedule", lambda block, cases: cases)

    def execute(job):
        seen.append(job[2])
        if job[2] == "F02":
            raise RuntimeError("worker interrupted")
        return job[2]

    monkeypatch.setattr(replay.profiler, "execute", execute)
    with pytest.raises(RuntimeError, match="worker interrupted"):
        replay.execute_block(("output", 0, "id", ["F01", "F02", "F03"]))
    assert seen == ["F01", "F02"]


def test_existing_output_is_never_overwritten(tmp_path):
    marker = tmp_path / "summary.json"
    marker.write_text("previous", encoding="utf8")
    with pytest.raises(FileExistsError):
        replay.run(SimpleNamespace(output=tmp_path))
    assert marker.read_text(encoding="utf8") == "previous"


@pytest.mark.parametrize("variant", ["matrix", "float32_time", "nan"])
def test_reject_non_scalar_or_nonfinite_observations(variant):
    def generate(name, block):
        t = np.zeros((8001, 2) if variant == "matrix" else 8001)
        v = t.copy()
        if variant == "nan":
            v[0] = np.nan
        if variant == "float32_time":
            t = t.astype(np.float32)
        return t, v, None, None

    with pytest.raises(ValueError, match="float64"):
        replay.schedule(0, ["invalid"], generate)


@pytest.mark.parametrize(
    "key",
    ["case", "block", "phase", "voltage", "time", "reference"],
)
def test_candidate_must_preserve_protocol_observation_and_truth(record, key):
    changes = {
        "case": "N02",
        "block": 15,
        "phase": 1.0,
        "time": record.time + 1e-7,
        "reference": record.reference + 1e-13,
        "voltage": -record.voltage,
    }
    with pytest.raises(ValueError, match="Input"):
        replay.validate_pair(record, replace(record, **{key: changes[key]}))


def test_even_matching_infinities_are_rejected(record):
    record.predictions[PRONY, 0] = np.inf
    with pytest.raises(ValueError, match="infinite"):
        replay.validate_pair(record, record)
