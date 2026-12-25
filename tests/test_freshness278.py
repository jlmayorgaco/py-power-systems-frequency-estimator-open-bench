"""Contract, metrics and registered challenges of output-freshness-v1 (#278)."""

import csv
import hashlib
import math

import numpy as np
import pytest
from scripts import freshness278 as study

from openfreqbench.adapters.freshness import (
    Declared,
    collect_stream,
    first_response,
    goertzel_declaration,
    newest_observed,
    rdft_declaration,
    valid_marks_new,
    zero_crossing_declaration,
)
from openfreqbench.estimators.common.types import EstimatorOutput
from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.metrics import freshness as fm

F = fm.FreshOutput
PROTOCOL_SHA256 = "76e04f1bf4eea72bd2793be0fdaf446da55ee01d25fb89ae15b09b500324dcd3"
EVIDENCE = study.ROOT / "docs/next/evidencia"


class Script:
    """Deliver a fixed list of (frequency, valid) and record the calls."""

    def __init__(self, outputs):
        self.outputs, self.index, self.resets = outputs, 0, 0

    def reset(self):
        self.resets += 1

    def update(self, voltage, timestamp=0.0):
        self.index += 1
        return EstimatorOutput(*self.outputs[self.index - 1])


def collect(outputs, declare=None, **options):
    n = len(outputs)
    return collect_stream(
        Script(outputs),
        np.zeros(n),
        np.arange(n) / 10,
        declare,
        **options,
    )


def test_registered_protocol_is_unchanged():
    path = study.ROOT / "docs/next/protocols/freshness278.json"
    text = path.read_text(encoding="utf-8").encode()
    assert hashlib.sha256(text).hexdigest() == PROTOCOL_SHA256


PREFIX = [F(60.0, "updated", 0.0, 0.0), F(60.1, "updated", 0.2, 0.1)]


@pytest.mark.parametrize(
    ("code", "output"),
    [
        ("future", F(60.2, "updated", 0.3, np.nextafter(0.3, 1))),
        ("future", F(60.2, "substitute", 0.3, 0.4)),
        ("clock", F(60.2, "unknown", 0.1)),
        ("clock", F(60.2, "unknown", 0.2)),
        ("clock", F(60.2, "unknown", 0.1, None, True)),
        ("decreasing_physical", F(60.2, "substitute", 0.3, 0.05)),
        ("decreasing_physical", F(60.2, "updated", 0.3, 0.05, True)),
        ("stale_update", F(60.2, "updated", 0.3, 0.1)),
        ("stale_update", F(60.2, "updated", 0.3, 0.1, True)),
        ("retained_mismatch", F(60.0, "retained", 0.3, 0.1)),
        ("retained_mismatch", F(60.1, "retained", 0.3, 0.2)),
        ("retained_mismatch", F(60.1, "retained", 0.3, 0.1, True)),
        ("fields", F(60.1, "updated", 0.3)),
        ("fields", F(60.1, "retained", 0.3)),
        ("fields", F(60.1, "unknown", 0.3, 0.3)),
        ("fields", F(60.1, "invalid", 0.3, 0.3)),
        ("fields", F(math.nan, "substitute", 0.3)),
        ("fields", F(math.inf, "unknown", 0.3)),
        ("fields", F(60.1, "unknown", math.nan)),
        ("fields", F(60.1, "updated", 0.3, math.nan)),
        ("fields", F(60.1, "fresh", 0.3, 0.3)),
    ],
)
def test_each_defect_is_rejected_and_leaves_the_stream_usable(code, output):
    validator = fm.FreshnessValidator()
    for item in PREFIX:
        validator.accept(item)
    with pytest.raises(fm.FreshnessError) as caught:
        validator.accept(output)
    assert caught.value.code == code
    validator.accept(F(60.1, "retained", 0.3, 0.1))
    validator.accept(F(60.2, "updated", 0.4, 0.4))


def test_retained_needs_an_update_first():
    assert fm.rejection_code([F(60.0, "retained", 0.1, 0.0)]) == "retained_mismatch"
    outputs = [F(60.0, "substitute", 0.0, 0.0), F(60.0, "retained", 0.1, 0.0)]
    assert fm.rejection_code(outputs) == "retained_mismatch"


def test_legacy_values_never_claim_freshness():
    assert fm.legacy_output(60.0, 1.0) == F(60.0, "unknown", 1.0)
    assert fm.legacy_output(60.0, 1.0, valid=False).state == "invalid"
    assert fm.legacy_output(math.nan, 1.0).state == "invalid"
    outputs = [(60.0, True), (60.0, True), (59.0, False), (math.nan, True)]
    result = collect(outputs)
    states = ["unknown", "unknown", "invalid", "invalid"]
    assert result.trace.state.tolist() == states
    assert np.isnan(result.trace.physical_s).all()
    assert result.historical_valid.tolist() == [True, True, False, False]
    assert fm.verdict(result.trace, [None], 1) == "unavailable"
    assert fm.hold_verdict(result.trace, 1) == "unavailable"
    assert fm.age_verdict(result.trace, 1, 0.95) == ("unavailable", 0.0)


def hand_trace():
    """Default, update, two holds, invalid, late update, reset, default, update."""
    return fm.FreshnessTrace.from_outputs(
        [
            F(60.0, "substitute", 0.0),
            F(59.0, "updated", 1.0, 1.0),
            F(59.0, "retained", 2.0, 1.0),
            F(59.0, "retained", 3.0, 1.0),
            F(math.nan, "invalid", 4.0),
            F(58.0, "updated", 5.0, 4.5),
            F(58.0, "retained", 6.0, 4.5),
            F(60.0, "substitute", 7.0, None, True),
            F(57.0, "updated", 9.0, 9.0),
            F(57.0, "retained", 10.0, 9.0),
        ],
    )


def test_metrics_on_a_hand_checked_trace():
    trace = hand_trace()
    assert fm.acquisitions(trace) == (1.0, 2.0)
    assert fm.holds(trace) == (
        fm.Hold(1.0, 2.0, False),
        fm.Hold(5.0, 1.0, True),
        fm.Hold(9.0, 1.0, True),
    )
    np.testing.assert_array_equal(
        fm.ages(trace),
        [np.nan, 0, 1, 2, np.nan, 0.5, 1.5, np.nan, 0, 1],
    )
    age = fm.age_summary(trace)
    assert (age.planned, age.support, age.median_s, age.max_s) == (10, 7, 1.0, 2.0)
    assert age.p95_s == pytest.approx(1.85)
    # The denominator is every planned instant, not the instants with an age.
    assert fm.age_verdict(trace, 1.0, 0.5) == ("met", 0.5)
    assert fm.age_verdict(trace, 1.0, 0.51) == ("exceeded", 0.5)
    assert fm.age_verdict(trace, 2.0, 0.95) == ("exceeded", 0.7)
    assert fm.hold_verdict(trace, 2.0) == "censored"
    assert fm.hold_verdict(trace, 1.5) == "exceeded"
    assert fm.verdict(trace, [1.0, 2.0], 2.0) == "met"
    assert fm.verdict(trace, [1.0, None], 2.0) == "censored"
    assert fm.verdict(trace, [3.0, None], 2.0) == "exceeded"


def test_recovery_needs_data_from_after_the_gap():
    trace = hand_trace()
    # The update at 5 s uses data from 4.5 s, so it does not end a gap at 4.6 s.
    assert fm.recovery(trace, 4.5) == 0.5
    assert fm.recovery(trace, 4.6) == pytest.approx(4.4)
    assert fm.recovery(trace, 4.6, 9.0) is None


def test_errors_keep_their_own_support_and_no_shift_is_applied():
    trace = hand_trace()
    reference = np.full(10, 58.0)
    table = fm.errors_by_state(trace, reference)
    support = {state: row.support for state, row in table.items()}
    assert support == {
        "updated": 3,
        "retained": 4,
        "substitute": 2,
        "invalid": 1,
        "unknown": 0,
    }
    assert {row.planned for row in table.values()} == {10}
    assert table["updated"].rmse_hz == pytest.approx(math.sqrt(2 / 3))
    assert table["substitute"].rmse_hz == 2.0
    assert math.isnan(table["invalid"].rmse_hz)
    assert fm.tolerance_recovery(trace, reference, 1.0, 0.0) == 9.0
    assert fm.tolerance_recovery(trace, reference, 1.0, 1.0, 3.5) == 0.0
    assert fm.tolerance_recovery(trace, reference, 1.0, 4.0, 7.0) == 1.0
    assert fm.tolerance_recovery(trace, reference, 0.5, 8.0) is None

    # A perfect reading delivered 5 samples late on a 2 Hz/s ramp keeps its error.
    ramp = 60 + 2 * np.arange(50) / 10
    late = [(ramp[max(i - 5, 0)], i >= 5) for i in range(50)]
    lagged = collect(late, lambda: lambda output: Declared("new", 5)).trace
    assert fm.errors_by_state(lagged, ramp)["updated"].rmse_hz == pytest.approx(1.0)
    updated = lagged.state == "updated"
    np.testing.assert_allclose(fm.ages(lagged)[updated], 0.5, atol=1e-12)


def test_sentinel_default_hold_and_withdrawn_values():
    outputs = [
        (60.0, False),  # start value
        (59.0, True),
        (59.0, False),
        (60.0, True),  # the method had no estimate
        (60.0, False),
        (58.0, True),
        (57.0, False),  # changed while withdrawn, so it is not a hold
    ]
    trace = collect(outputs, goertzel_declaration).trace
    assert trace.state.tolist() == [
        "substitute",
        "updated",
        "retained",
        "substitute",
        "substitute",
        "updated",
        "invalid",
    ]
    np.testing.assert_allclose(
        trace.physical_s,
        [np.nan, 0.1, 0.1, np.nan, np.nan, 0.5, np.nan],
    )
    # Without a sentinel the same bits are a measurement.
    plain = collect(outputs, lambda: valid_marks_new(60.0)).trace
    assert plain.state[3:5].tolist() == ["updated", "retained"]


def test_a_start_value_other_than_the_default_is_withdrawn():
    trace = collect([(61.0, False)], lambda: valid_marks_new(60.0)).trace
    assert trace.state.tolist() == ["invalid"]


def test_repaired_samples_cannot_support_an_update():
    observed = np.array([False, True, False, False, True])
    source = newest_observed(np.arange(5) / 10, observed)
    np.testing.assert_allclose(source, [np.nan, 0.1, 0.1, 0.1, 0.4])
    outputs = [(59.0 - i, True) for i in range(5)]
    trace = collect(outputs, lambda: valid_marks_new(60.0), source_s=source).trace
    expected = ["substitute", "updated", "substitute", "substitute", "updated"]
    assert trace.state.tolist() == expected
    np.testing.assert_allclose(fm.ages(trace), [np.nan, 0, 0.1, 0.2, 0], atol=1e-12)


def test_a_source_clock_from_the_future_is_rejected():
    with pytest.raises(fm.FreshnessError, match="future"):
        collect([(59.0, True)], lambda: valid_marks_new(60.0), source_s=[0.1])


def test_reset_clears_the_hold_and_restarts_the_declaration():
    outputs = [(59.0, True), (59.0, False), (59.0, False), (60.0, False), (58.0, True)]
    result = collect(outputs, lambda: valid_marks_new(60.0), resets=(2,))
    trace = result.trace
    assert trace.reset.tolist() == [False, False, True, False, False]
    expected = ["updated", "retained", "invalid", "substitute", "updated"]
    assert trace.state.tolist() == expected
    assert fm.acquisitions(trace)[1] == pytest.approx(0.2)
    method = Script(outputs)
    collect_stream(method, np.zeros(5), np.arange(5) / 10, resets=(2, 4))
    assert method.resets == 2
    with pytest.raises(ValueError, match="Reset"):
        collect(outputs, resets=(5,))


def test_a_hold_does_not_survive_a_reset():
    events = iter([Declared("new"), Declared("same"), Declared("same")])
    trace = collect(
        [(59.0, True)] * 3,
        lambda: lambda output: next(events),
        resets=(2,),
    ).trace
    assert trace.state.tolist() == ["updated", "retained", "invalid"]


def test_a_withdrawn_value_is_never_scored_even_if_it_is_right():
    trace = collect([(59.0, True), (59.0, False)]).trace
    row = fm.errors_by_state(trace, [59.0, 59.0])["invalid"]
    assert row.support == 1
    assert math.isnan(row.rmse_hz)
    assert fm.tolerance_recovery(trace, [59.0, 59.0], 1.0, 0.0) is None


def test_offline_values_have_no_clock():
    result = fm.offline_result([60.0, 59.0, math.nan], [True, False, True])
    assert result.state.tolist() == ["unknown", "invalid", "invalid"]
    assert not hasattr(result, "emission_s")
    for metric in (fm.acquisitions, fm.holds, fm.age_summary):
        with pytest.raises(TypeError, match="streaming"):
            metric(result)
    with pytest.raises(TypeError, match="streaming"):
        fm.recovery(result, 0.0)


def test_repeated_run_is_only_a_heuristic():
    assert fm.longest_repeated_run([1, 1, 1, 2, 2]) == 2
    assert fm.longest_repeated_run([1.0, 1.0 + 1e-12, 1.0]) == 0
    assert fm.longest_repeated_run([1.0]) == 0


def test_zero_crossing_start_value_is_not_a_measurement():
    """As in #253, the historical mask accepts nominal start values here."""
    t = np.arange(400) / 10_000
    voltage = np.sin(2 * np.pi * 59.3 * t + 0.37)
    method = EstimatorRegistry.build("ZeroCrossing", config={"fs": 10_000.0})
    result = collect_stream(
        method,
        voltage,
        t,
        lambda: zero_crossing_declaration(method),
    )
    first = int(np.flatnonzero(result.trace.state == "updated")[0])
    assert (result.trace.state[:first] == "substitute").all()
    assert (result.trace.frequency_hz[:first] == 60.0).all()
    assert result.historical_valid[:first].any()
    assert result.trace.state[first + 1] == "retained"


def test_a_rejected_crossing_keeps_the_last_measurement():
    t = np.arange(1200) / 10_000
    voltage = np.sin(2 * np.pi * 60 * t + 0.37 + 2.0 * (t >= 0.06))
    build = EstimatorRegistry.build
    reader = build("ZeroCrossing", config={"fs": 10_000.0})
    decisions = []
    for v, now in zip(voltage, t, strict=True):
        reader.update(float(v), float(now))
        decisions.append(reader.decision)
    method = build("ZeroCrossing", config={"fs": 10_000.0})
    trace = collect_stream(
        method,
        voltage,
        t,
        lambda: zero_crossing_declaration(method),
    ).trace
    rejected = np.array(decisions) == "rejected"
    assert rejected.any()
    assert (trace.state[rejected] == "retained").all()


def test_rdft_needs_the_mask_that_marks_new_values():
    legacy = EstimatorRegistry.build("RDFT", config={"fs": 10_000.0})
    with pytest.raises(ValueError, match="in-band-v1"):
        rdft_declaration(legacy)
    with pytest.raises(TypeError):
        zero_crossing_declaration(legacy)


def test_probe_measures_dependence_and_not_the_declaration():
    voltage, times = np.arange(30.0), np.arange(30) / 10

    class Echo:
        def __init__(self, lag):
            self.lag = lag
            self.reset()

        def reset(self):
            self.seen = [0.0] * self.lag

        def update(self, voltage, timestamp=0.0):
            self.seen.append(voltage)
            return EstimatorOutput(self.seen[-1 - self.lag], True)

    assert first_response(lambda: Echo(0), voltage, times, 10) == 0
    assert first_response(lambda: Echo(7), voltage, times, 10) == 7
    assert first_response(lambda: study.Nominal(60), voltage, times, 10) is None


def test_the_collector_keeps_every_registered_output():
    assert study.collector_fingerprints() == 40


# Windows that hold only repaired samples leave rounding residue in the spectral
# methods, so the numbers of the other cases may differ between platforms.
STABLE = ("intact", "held_nominal", "frozen", "known_delay", "rate_change")


def test_registered_expectations_and_stored_rows():
    run = study.Study(seeds=(1,))
    run.execute()
    failed = [row for row in run.checks if row["result"] != "holds"]
    assert not failed
    assert {row["expectation"] for row in run.checks} == {
        *(f"E{i}" for i in range(1, 10)),
        "E12",
    }
    path = EVIDENCE / "freshness-278-streaming.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        stored = [
            row
            for row in csv.DictReader(stream)
            if row["seed"] == "1" and row["case"] in STABLE
        ]
    new = [study.formatted(r) for r in run.streaming if r["case"] in STABLE]
    assert len(new) == len(stored) > 0
    for before, after in zip(stored, new, strict=True):
        assert before.keys() == after.keys()
        for key, value in before.items():
            try:
                assert float(after[key]) == pytest.approx(float(value), abs=1e-3), key
            except ValueError:
                assert after[key] == value, key


def test_stored_checks_list_every_expectation():
    path = EVIDENCE / "freshness-278-checks.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 193
    assert [row for row in rows if row["expectation"] == "E10"] == study.rejections()
