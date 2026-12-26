"""Independent checks of the three-phase records, front end and contrasts of #226."""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest
from scripts import (
    sequence226 as seq,
    sequence226_report as report,
    sequence226_tables as tables,
)

from openfreqbench.estimators.common.types import EstimatorOutput
from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.experimental.sequence_frontend import (
    PositiveSequenceFrontEnd,
    clarke,
)
from openfreqbench.experimental.sequence_signals import (
    SequenceEvent,
    polar,
    sequence_of,
    synthesize,
)

P = seq.load_protocol()
BALANCED = SequenceEvent((0, 1, 0))
MIXED = SequenceEvent((0.1 - 0.2j, 0.8 + 0.1j, -0.3 + 0.25j))
NOMINALS = pytest.mark.parametrize("nominal", [50, 60])


def noisy(case="sag_a", nominal=60, order="abc"):
    clean = seq.clean_record(
        P,
        seq.event(P["cases"][case]),
        nominal,
        "ramp",
        0.4,
        order,
    )
    return clean.abc + seq.channel_noise(P, P["calibration_seed"], 1)


@NOMINALS
def test_every_fixture_returns_its_known_phasors(nominal):
    rows = [r for r in seq.fixtures(P) if r["nominal_hz"] == nominal]
    assert {r["fixture"] for r in rows} == set(seq.FIXTURES)
    assert all(r["passed"] for r in rows)


@NOMINALS
def test_balanced_waveform_has_unit_peak_and_b_follows_a(nominal):
    # Plain cosines, written without any phasor.
    t = (np.arange(9000) - 3000 + 0.5) / 10_000
    angle = 0.3 + 2 * math.pi * nominal * (t - 0.3)
    lag = 2 * math.pi / 3
    expected = np.stack([np.cos(angle), np.cos(angle - lag), np.cos(angle + lag)], 1)
    record = synthesize(BALANCED, nominal_hz=nominal, clearing_angle=0.3)
    np.testing.assert_allclose(record.abc, expected, atol=1e-10)
    np.testing.assert_array_equal(record.t, t)
    swapped = synthesize(BALANCED, nominal_hz=nominal, clearing_angle=0.3, order="acb")
    np.testing.assert_allclose(swapped.abc, expected[:, [0, 2, 1]], atol=1e-10)


def test_negative_sequence_makes_b_lead_and_zero_sequence_is_common():
    t = (np.arange(3000) + 0.5) / 10_000
    angle = 2 * math.pi * 50 * (t - 0.3)
    lag = 2 * math.pi / 3
    negative = synthesize(SequenceEvent((0, 0, 1)), nominal_hz=50).abc[3000:6000]
    np.testing.assert_allclose(negative[:, 1], np.cos(angle + lag), atol=1e-10)
    np.testing.assert_allclose(negative[:, 2], np.cos(angle - lag), atol=1e-10)
    zero = synthesize(SequenceEvent((1, 0, 0)), nominal_hz=50).abc[3000:6000]
    np.testing.assert_allclose(zero, np.cos(angle)[:, None] * np.ones(3), atol=1e-10)


def test_phase_a_sag_has_the_textbook_sequence_content():
    v0, v1, v2 = sequence_of(polar(0.5, 0), polar(1, -120), polar(1, 120))
    assert v1 == pytest.approx(5 / 6)
    assert v0 == pytest.approx(-1 / 6)
    assert v2 == pytest.approx(-1 / 6)


def test_unbalanced_sag_phasors_match_the_registered_scenario():
    # e20_unbalanced_sags.py: B and C at 0.5 with +15 and -15 degrees.
    record = synthesize(seq.event(P["cases"]["sag_bc"]), nominal_hz=60)
    window = slice(3000, 6000)
    angle = record.theta[window]
    b = 0.5 * np.cos(angle - 2 * math.pi / 3 + math.radians(15))
    c = 0.5 * np.cos(angle + 2 * math.pi / 3 - math.radians(15))
    np.testing.assert_allclose(record.abc[window, 0], np.cos(angle), atol=1e-12)
    np.testing.assert_allclose(record.abc[window, 1], b, atol=1e-12)
    np.testing.assert_allclose(record.abc[window, 2], c, atol=1e-12)


@NOMINALS
def test_no_sample_falls_on_an_event_and_the_fault_has_3000_samples(nominal):
    record = synthesize(MIXED, nominal_hz=nominal)
    assert np.abs(record.t).min() == pytest.approx(5e-5)
    assert np.abs(record.t - 0.3).min() == pytest.approx(5e-5)
    inside = np.isclose(record.phasors[:, 1], MIXED.fault[1])
    np.testing.assert_array_equal(np.flatnonzero(inside), np.arange(3000, 6000))


@NOMINALS
def test_inverse_detects_one_sample_of_skew(nominal):
    # A late channel b leaks sin(pi f/fs)*2/3 into the negative sequence.
    record = seq.clean_record(P, BALANCED, nominal, "tone", 0.7)
    x = record.abc.copy()
    x[1:, 1] = record.abc[:-1, 1]
    window = slice(3000, 6000)
    _, _, v2, _ = seq.recover(record.theta[window], x[window])
    assert abs(v2) == pytest.approx(2 / 3 * math.sin(math.pi * nominal / 1e4), rel=1e-6)


@NOMINALS
def test_reference_is_the_derivative_of_the_positive_sequence_angle(nominal):
    case = seq.event(P["cases"]["decay_0.6"])
    record = seq.clean_record(P, case, nominal, "ramp", 0.7)
    angle = record.theta + np.angle(record.phasors[:, 1])
    turning = np.diff(np.unwrap(angle)) * 1e4 / (2 * math.pi)
    middle = (record.reference_hz[1:] + record.reference_hz[:-1]) / 2
    keep = np.r_[0:2998, 3001:5998, 6001:8999]
    np.testing.assert_allclose(turning[keep], middle[keep], atol=1e-6)
    # Phase a alone turns at another rate while the negative sequence decays.
    whole = record.theta + np.angle(record.phasors.sum(axis=1))
    own = np.diff(np.unwrap(whole)) * 1e4 / (2 * math.pi)
    own_reference = (record.phase_a_hz[1:] + record.phase_a_hz[:-1]) / 2
    np.testing.assert_allclose(own[6001:], own_reference[6001:], atol=1e-4)
    assert record.phase_a_hz[6000] - record.reference_hz[6000] < -1.1


@pytest.mark.parametrize(
    ("magnitude", "defined"),
    [(0.0499, False), (0.05, True), (0.0501, True), (0.0, False)],
)
def test_reference_threshold(magnitude, defined):
    record = synthesize(
        SequenceEvent((0, magnitude, 0.5)),
        nominal_hz=60,
        undefined_below_pu=P["reference"]["undefined_below_pu"],
    )
    assert np.isfinite(record.reference_hz[3000:6000]).all() == defined
    assert np.isnan(record.reference_hz[3000:6000]).all() != defined
    assert np.isfinite(record.reference_hz[np.r_[0:3000, 6000:9000]]).all()


def test_one_undefined_instant_withholds_the_whole_window():
    ref = np.full(100, 60.0)
    ref[30] = np.nan
    assert np.isnan(seq.gate_reference(ref, (0, 50))).all()
    np.testing.assert_array_equal(seq.gate_reference(ref, (50, 100))[50:], 60.0)
    trace = (np.full(9000, 60.1), np.ones(9000, dtype=bool))
    full = np.full(9000, 60.0)
    full[5999] = np.nan
    row = report.compare(P, trace, trace, full, "settled")
    assert not row["eligible"] and row["reason"] == "reference"
    assert math.isnan(row["rmse"]) and math.isnan(row["peak"])
    after = report.compare(P, trace, trace, full, "rec_onset")
    assert after["eligible"] and after["rmse"] == pytest.approx(0.1)
    assert after["peak"] == pytest.approx(0.1)


def test_missing_support_is_not_reported_as_an_undefined_reference():
    good = (np.full(9000, 60.1), np.ones(9000, dtype=bool))
    poor = (good[0], np.arange(9000) % 10 != 0)
    row = report.compare(P, poor, good, np.full(9000, 60.0), "settled")
    assert not row["eligible"] and row["reason"] == "support"


@NOMINALS
def test_front_end_returns_the_positive_sequence_with_unit_scale(nominal):
    record = seq.clean_record(P, MIXED, nominal, "tone", 0.7)
    out, valid = PositiveSequenceFrontEnd(1e4, nominal).run(record.abc)
    expected = MIXED.fault[1] * np.exp(1j * record.theta)
    # Lagrange interpolation is not exact at 60 Hz (41.667 samples).
    np.testing.assert_allclose(out[3100:6000], expected[3100:6000], atol=1e-6)
    assert valid[3100:].all()
    # The declared order selects the sequence.
    swapped = record.abc[:, [0, 2, 1]]
    right, _ = PositiveSequenceFrontEnd(1e4, nominal, "acb").run(swapped)
    np.testing.assert_array_equal(right, out)
    wrong, _ = PositiveSequenceFrontEnd(1e4, nominal).run(swapped)
    crossed = MIXED.fault[2] * np.exp(1j * record.theta)
    np.testing.assert_allclose(wrong[3100:6000], crossed[3100:6000], atol=1e-6)


def test_clarke_is_amplitude_invariant_and_ignores_the_zero_sequence():
    record = synthesize(BALANCED, nominal_hz=50, clearing_angle=0.2)
    s = clarke(record.abc)
    np.testing.assert_allclose(s, np.exp(1j * record.theta), atol=1e-10)
    np.testing.assert_allclose(clarke(record.abc + 0.4), s, atol=1e-12)
    with pytest.raises(ValueError, match="shape"):
        clarke(record.abc[:, :2])
    with pytest.raises(ValueError, match="order"):
        clarke(record.abc, "bca")


@NOMINALS
def test_front_end_stream_equals_block_and_reads_no_future_sample(nominal):
    x = noisy(nominal=nominal)[:700]
    front = PositiveSequenceFrontEnd(1e4, nominal)
    whole, valid = front.run(x)
    stream = [front.update(*row) for row in x.tolist()]
    np.testing.assert_allclose([s.positive for s in stream], whole, atol=1e-14)
    np.testing.assert_array_equal([s.valid for s in stream], valid)
    for end in (1, 40, 43, 44, 51, 500):
        prefix, ok = front.run(x[:end])
        np.testing.assert_array_equal(prefix, whole[:end])
        np.testing.assert_array_equal(ok, valid[:end])
        changed = x.copy()
        changed[end:] = 1e3
        np.testing.assert_array_equal(front.run(changed)[0][:end], whole[:end])
    front.reset()
    assert [front.update(*row) for row in x[:200].tolist()] == stream[:200]


@NOMINALS
def test_front_end_masks_only_the_samples_that_touch_a_gap(nominal):
    x = noisy(nominal=nominal)[:600]
    x[300, 1] = np.nan
    x[400, 2] = np.inf
    front = PositiveSequenceFrontEnd(1e4, nominal)
    with np.errstate(invalid="ignore"):
        _, valid = front.run(x)
    taps = [50] if nominal == 50 else [40, 41, 42, 43]
    start = 50 if nominal == 50 else 43
    lost = [n + lag for n in (300, 400) for lag in [0, *taps]]
    expected = np.setdiff1d(np.arange(start, 600), lost)
    np.testing.assert_array_equal(np.flatnonzero(valid), expected)
    stream = [front.update(*row).valid for row in x.tolist()]
    np.testing.assert_array_equal(stream, valid)


@NOMINALS
def test_declared_group_delay_matches_the_measured_phase_slope(nominal):
    front = PositiveSequenceFrontEnd(1e4, nominal)
    t = np.arange(4000) / 1e4
    phases = []
    for f in (nominal - 0.5, nominal + 0.5):
        angle = 2 * math.pi * f * t
        third = 2 * math.pi / 3
        x = np.stack([np.cos(angle), np.cos(angle - third), np.cos(angle + third)], 1)
        phases.append(np.angle(front.run(x)[0][2000] * np.exp(-1j * angle[2000])))
    measured = -(phases[1] - phases[0]) / (2 * math.pi)
    assert measured == pytest.approx(front.group_delay_s, rel=1e-3)
    assert front.describe()["group_delay_ms"] == pytest.approx(1000 / (8 * nominal))


@pytest.mark.parametrize("fs, nominal", [(300, 50), (1e4, 0), (math.nan, 50)])
def test_front_end_rejects_unusable_rates(fs, nominal):
    with pytest.raises(ValueError):
        PositiveSequenceFrontEnd(fs, nominal)


def test_closed_forms_hold():
    rows = report.analytic(P)
    assert len(rows) == 10
    assert all(r["passed"] for r in rows), rows


def test_phase_a_track_cannot_observe_a_sag_in_b_and_c():
    clean = noisy("balanced")
    sag = noisy("sag_bc")
    assert not np.array_equal(clean, sag)
    names = ["SRF_PLL", "DDSRF_PLL", "DSOGI_FLL"]
    a, _ = seq.tracks(P, clean, 60, names=names)
    b, _ = seq.tracks(P, sag, 60, names=names)
    for name in [*names, "hann3c"]:
        np.testing.assert_array_equal(a[name, "phase_a"][0], b[name, "phase_a"][0])
        assert not np.array_equal(a[name, "front_end"][0], b[name, "front_end"][0])


def test_registered_methods_declare_one_channel_and_the_gate_matches_the_protocol():
    names = EstimatorRegistry.list_names()
    assert not any(EstimatorRegistry.get(n).SPEC.is_three_phase for n in names)
    access = pd.read_csv(report.EVIDENCE / "access.csv")
    assert sorted(access.method) == sorted(names)
    entered = access[access.enters].method
    assert sorted(entered) == sorted(P["methods"]["registered"])


def test_unmatched_contrasts_are_refused():
    kind = seq.contrast_kind
    assert kind(("TFT", "front_end"), ("TFT", "phase_a")) == "front_end"
    assert kind(("hann3c_sv", "front_end"), ("hann3c_sv", "abc")) == "matched"
    for a, b in (
        (("TFT", "front_end"), ("LKF", "front_end")),
        (("TFT", "front_end"), ("LKF", "phase_a")),
        (("hann3c_sv", "abc"), ("hann3c", "phase_a")),
        (("TFT", "abc"), ("TFT", "phase_a")),
        (("TFT", "phase_a"), ("TFT", "front_end")),
        (("TFT", "phase_a"), ("TFT", "phase_a")),
    ):
        with pytest.raises(ValueError, match="Withheld"):
            kind(a, b)


def test_blocks_cover_the_clearing_quadrants_and_channels_are_independent():
    seed = P["confirmation_seed"]
    angles = np.array([seq.clearing_angle(seed, b) for b in range(60)])
    np.testing.assert_array_equal(angles // (math.pi / 2), np.arange(60) % 4)
    record = seq.clean_record(P, BALANCED, 60, "ramp", angles[1])
    # The clearing lies between samples 5999 and 6000.
    assert record.theta[5999] < angles[1] < record.theta[6000]
    noise = seq.channel_noise(P, seed, 0)
    assert np.abs(np.corrcoef(noise.T) - np.eye(3)).max() < 0.05
    np.testing.assert_allclose(noise.std(axis=0), math.sqrt(0.5e-4), rtol=0.05)
    np.testing.assert_array_equal(noise, seq.channel_noise(P, seed, 0))


def test_a_raising_method_is_recorded_as_unavailable(monkeypatch):
    def fail(p, name, x, nominal):
        raise ValueError("synthetic")

    monkeypatch.setattr(seq, "stream", fail)
    found, failures = seq.tracks(P, noisy(), 60, names=["TFT"])
    assert [f["track"] for f in failures] == ["phase_a", "front_end"]
    assert not found["TFT", "phase_a"][1].any()


def test_tail_statistics_use_the_worst_blocks_and_need_all_of_them():
    base = dict(nominal_hz=50, carrier="ramp", case="x", method="TFT", window="settled")
    rows = [
        base
        | dict(
            contrast="front_end",
            block=b,
            eligible=True,
            rmse=float(b),
            rmse_baseline=1.0,
            peak=2.0 * b,
            peak_baseline=1.5,
        )
        for b in range(60)
    ]
    table = report.tails(pd.DataFrame(rows), 60).set_index("track")
    front = table.loc["front_end"]
    assert (front["max"], front["worst3"], front["median"]) == (59, 58, 29.5)
    assert front["p95"] == pytest.approx(np.percentile(np.arange(60), 95))
    assert front["peak"] == 118 and table.loc["phase_a", "worst3"] == 1
    rows[7]["eligible"] = False
    withheld = report.tails(pd.DataFrame(rows), 60)
    assert withheld[["mean", "median", "max", "peak"]].isna().all().all()


def test_stored_evidence_is_complete_and_consistent():
    folder = report.EVIDENCE
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
    for name, expected in manifest["published"].items():
        assert report.file_hash(folder / name) == expected, name
    result = json.loads((folder / "result.json").read_text(encoding="utf8"))
    assert result["split"] == "confirmation" and result["blocks"] == 60
    assert result["records"] == 60 * 2 * 2 * len(P["cases"])
    table = pd.read_csv(folder / "effects.csv.gz")
    lost = table[table.case.eq("near_zero_v1")]
    lost = lost[lost.window.isin(["onset", "transition", "settled"])]
    assert lost.rmse.isna().all() and (lost.reason == "reference").all()
    assert set(table[table.contrast == "matched"].method) == {"hann3c_sv"}


def test_note_and_tables_follow_from_the_stored_evidence():
    stored = (report.EVIDENCE / "tables.md").read_text(encoding="utf8")
    assert stored == tables.build()
    note = (report.EVIDENCE.parents[1] / "SECUENCIA226.md").read_text(encoding="utf8")
    for window in ("settled", "rec_early"):
        for nominal in (50, 60):
            title = f"## mean RMSE, ramp, {window}, {nominal} Hz (mHz)\n\n"
            assert stored.split(title)[1].split("\n\n")[0] in note


def test_undefined_share_counts_only_instants_without_a_reference():
    # hann3c is invalid during warm-up, so the whole-record share is below one.
    p = P | dict(
        nominal_hz=[60],
        carriers={"tone": ""},
        cases={"near_zero_v1": P["cases"]["near_zero_v1"]},
        methods=P["methods"] | dict(registered=[]),
    )
    rows = report.trial(p, P["calibration_seed"], 0)[2]
    assert {r["track"] for r in rows} == {"phase_a", "abc", "front_end"}
    assert [r["reported"] for r in rows] == [1.0] * 4


def test_tracks_feed_the_declared_input_and_keep_the_front_end_mask(monkeypatch):
    x = noisy("ratio_0.6")
    front, ready = PositiveSequenceFrontEnd(1e4, 60).run(x)
    seen = {}

    def everything_valid(name, v):
        seen.setdefault(name, []).append(v)
        return np.zeros(len(v)), np.ones(len(v), dtype=bool)

    monkeypatch.setattr(seq, "stream", lambda p, name, v, f: everything_valid(name, v))
    monkeypatch.setattr(seq, "hann3c", lambda v, f: everything_valid("hann3c", v))
    found, _ = seq.tracks(P, x, 60, names=["TFT"])
    for got, expected in zip(seen["TFT"], (x[:, 0], front.real), strict=True):
        np.testing.assert_array_equal(got, expected)
    for got, expected in zip(
        seen["hann3c"],
        (x[:, 0], front.real, clarke(x), front),
        strict=True,
    ):
        np.testing.assert_array_equal(got, expected)
    assert not ready[:43].any() and ready[43:].all()
    for (_, track), (_, valid) in found.items():
        expected = ready if track == "front_end" else np.ones(len(x), dtype=bool)
        np.testing.assert_array_equal(valid, expected)


def test_estimators_receive_the_timestamp_of_their_sample(monkeypatch):
    times = []

    class Probe:
        def __init__(self, config):
            pass

        @staticmethod
        def default_config():
            return {}

        def update(self, voltage, timestamp):
            times.append(timestamp)
            return EstimatorOutput(60.0)

    monkeypatch.setattr(seq.EstimatorRegistry, "get", lambda name: Probe)
    record = seq.clean_record(P, BALANCED, 60, "tone", 0.7)
    seq.stream(P, "probe", record.abc[:, 0], 60)
    np.testing.assert_allclose(times, record.t, atol=1e-12)
