"""Independent checks of the acquisition chain in protocol acquisition-282-v1."""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest
from scripts import (
    acquisition282 as acq,
    acquisition282_report as report,
    acquisition282_supplement as extra,
)
from scripts.noise225 import estimate, noise_record, phase_draw, signal_record

from openfreqbench.application.paired import BlockMethod, EventCase, run_paired
from openfreqbench.io.physical import (
    Domain,
    PhysicalMetadata,
    PhysicalRecord,
    ReferenceKind,
    load_record,
    save_record,
)

P = report.load_protocol()
IDENTITY = [P["calibration_seed"], 3]
CLEAN = np.zeros(acq.N)
NAMES = list(P["conditions"])


def record(name="baseline", severity="ramp", nominal=60, kind="gaussian", ident=None):
    ident = ident or IDENTITY
    noise, _ = noise_record(kind, acq.N, ident, snr_db=P["snr_db"])
    spec = report.condition(P, name)
    return acq.acquire(severity, phase_draw(ident), nominal, noise, spec, ident)


@pytest.mark.parametrize("severity", ["ramp", "composite"])
@pytest.mark.parametrize("kind", ["clean", "gaussian", "ar1", "clustered"])
def test_baseline_is_bit_identical_to_225(severity, kind):
    # Uses the 225 confirmation seed, so a recorded 225 input is reproduced.
    ident = [225200, 7]
    clean, ref = signal_record(severity, phase_draw(ident))
    noise, _ = noise_record(kind, acq.N, ident, snr_db=40)
    ours = record("baseline", severity, 60, kind, ident)
    np.testing.assert_array_equal(ours.voltage, clean + noise)
    np.testing.assert_array_equal(ours.reference_hz, ref)
    assert ours.observed.all()


@pytest.mark.parametrize("nominal", [50, 60])
@pytest.mark.parametrize("name", NAMES)
def test_seed_determines_input_and_reference_never_changes(name, nominal):
    a = record(name, "composite", nominal)
    b = record(name, "composite", nominal)
    np.testing.assert_array_equal(a.voltage, b.voltage)
    np.testing.assert_array_equal(a.observed, b.observed)
    base = record("baseline", "composite", nominal)
    np.testing.assert_array_equal(a.reference_hz, base.reference_hz)
    assert np.isfinite(a.reference_hz).all()
    if name != "baseline":
        assert not np.array_equal(a.voltage, base.voltage)
    other = record(name, "composite", nominal, ident=[P["calibration_seed"], 4])
    assert not np.array_equal(a.voltage, other.voltage)


def test_acquisition_draws_are_separate_from_the_225_stream():
    # Trailing zeros do not change a SeedSequence, hence streams 1 and 2.
    def first(entropy):
        return np.random.default_rng(entropy).random(4)

    np.testing.assert_array_equal(first(IDENTITY), first([*IDENTITY, 0]))
    streams = [first([*IDENTITY, k]) for k in (acq.JITTER_STREAM, acq.LOSS_STREAM)]
    for s in streams:
        assert not np.array_equal(s, first(IDENTITY))
    assert not np.array_equal(*streams)
    # The jitter innovations scale and do not depend on other settings.
    one, ten = (record(f"jitter_{u}us").offset_s for u in (1, 10))
    np.testing.assert_allclose(ten, 10 * one, rtol=1e-12)
    np.testing.assert_array_equal(
        record("loss_1pct_none").observed,
        record("combined", nominal=50, kind="ar1").observed,
    )


def test_reference_matches_the_derivative_of_the_analytic_phase():
    t = acq.labels()
    for nominal in (50, 60):
        # sin(a+pi/2) and sin(a) give the phase without copying its formula.
        s = acq.waveform("ramp", 0.4, nominal, t)
        c = acq.waveform("ramp", 0.4 + np.pi / 2, nominal, t)
        turn = np.angle((c + 1j * s)[1:] * np.conj((c + 1j * s)[:-1]))
        measured = turn * acq.FS / (2 * np.pi)
        midpoint = np.convolve(acq.reference("ramp", nominal), [0.5, 0.5], "valid")
        np.testing.assert_allclose(measured, midpoint, atol=1e-8)


@pytest.mark.parametrize("nominal", [50, 60])
@pytest.mark.parametrize("ppm", [-100, 100])
def test_drift_is_a_rate_error_in_the_labelled_time(nominal, ppm):
    spec = acq.Acquisition(drift_ppm=ppm)
    r = acq.acquire("tone", 0.3, nominal, CLEAN, spec, IDENTITY)
    # 0.8 s times 100 ppm is 80 microseconds, below one sample.
    assert r.offset_s[0] == 0
    assert r.offset_s[-1] == pytest.approx(ppm * 0.8e-6, rel=1e-9)
    y, valid = acq.hann3c(r.voltage, nominal)
    assert np.mean(y[valid]) - nominal == pytest.approx(nominal * ppm * 1e-6, rel=1e-4)


def test_event_boundary_follows_the_true_instant():
    # A late sample already sees the event. An early one still sees the past.
    tau = np.array([-1e-6, 0.0, 1e-6])
    v = acq.waveform("composite", 0.5, 60, tau)
    before = math.sin(0.5 - 2 * math.pi * 60 * 1e-6)
    after = 0.75 * math.sin(0.5 + math.pi / 4) + 0.15
    assert v[0] == pytest.approx(before, abs=1e-12)
    assert v[1] == pytest.approx(after, abs=1e-12)
    for ppm, seen in ((-100, before), (100, after)):
        spec = acq.Acquisition(drift_ppm=ppm)
        r = acq.acquire("composite", 0.5, 60, CLEAN, spec, IDENTITY)
        assert r.voltage[acq.EVENT] == pytest.approx(seen, abs=0.02)
        assert r.reference_hz[acq.EVENT] == 60


def test_reordered_sampling_instants_are_rejected():
    with pytest.raises(ValueError, match="reorders"):
        acq.clock_offset(acq.Acquisition(jitter_us=100), IDENTITY)


@pytest.mark.parametrize("bits", [8, 12])
def test_quantizer_against_scalar_codes(bits):
    x = np.r_[np.linspace(-3, 3, 1001), record("baseline").voltage[:500]]
    step = 4 / 2**bits
    codes = [
        max(-(2 ** (bits - 1)), min(2 ** (bits - 1) - 1, round(v / step))) for v in x
    ]
    y = acq.quantize(x, bits, 2.0)
    np.testing.assert_array_equal(y, np.array(codes) * step)
    inside = np.abs(x) < 2 - step
    assert np.max(np.abs(y - x)[inside]) <= step / 2 + 1e-15
    assert y.min() == -2
    assert y.max() == 2 - step


def test_clipping_is_symmetric_and_hits_both_tails():
    spec = acq.Acquisition(clip_pu=0.7)
    r = acq.acquire("tone", 0.3, 50, CLEAN, spec, IDENTITY)
    raw = [math.sin(0.3 + 2 * math.pi * 50 * t) for t in acq.labels()]
    expected = [max(-0.7, min(0.7, v)) for v in raw]
    np.testing.assert_allclose(r.voltage, expected, atol=1e-11)
    assert r.voltage.max() == 0.7
    assert r.voltage.min() == -0.7


def test_loss_mask_follows_the_registered_probability():
    uniform = np.random.default_rng([*IDENTITY, 2]).random(acq.N)
    r = record("loss_1pct_none")
    np.testing.assert_array_equal(r.observed, uniform >= 0.01)
    np.testing.assert_array_equal(np.isnan(r.delivered), uniform < 0.01)
    # Independent of the comparison above: 80 expected, standard deviation 8.9.
    assert 53 <= (~r.observed).sum() <= 107


def scalar_repair(v, method, delay):
    """Streaming version. It only reads samples that have already arrived."""
    out, seen = [], []
    for k, x in enumerate(v):
        seen.append(x)

        def hold(i, seen=seen):
            return next((s for s in reversed(seen[: i + 1]) if math.isfinite(s)), 0.0)

        if method == "hold":
            out.append(hold(k))
            continue
        i = k - delay
        if i < 0:
            out.append(hold(0))
            continue
        a = next((j for j in range(i, -1, -1) if math.isfinite(seen[j])), None)
        b = next((j for j in range(i, k + 1) if math.isfinite(seen[j])), None)
        if a is None or b is None or a == b:
            out.append(hold(i))
        else:
            out.append(seen[a] + (seen[b] - seen[a]) * (i - a) / (b - a))
    return np.array(out)


@pytest.mark.parametrize("method", ["hold", "linear"])
@pytest.mark.parametrize("lead", [0, 3])
def test_repair_against_a_streaming_loop(method, lead):
    rng = np.random.default_rng(9)
    v = rng.normal(size=400)
    v[rng.random(400) < 0.2] = np.nan
    v[:lead] = np.nan
    v[100:110] = np.nan  # Longest gap that a delay of 10 can bridge.
    v[200:211] = np.nan  # One sample too long.
    # Unequal ends, so holding and interpolating differ at the limit.
    v[99], v[110], v[199], v[211] = 1.0, 2.0, 1.0, 2.0
    np.testing.assert_allclose(
        acq.repair(v, method, 10),
        scalar_repair(v, method, 10),
        atol=1e-14,
    )


@pytest.mark.parametrize("method", ["hold", "linear"])
def test_repair_ignores_future_samples(method):
    v = record("loss_1pct_none").voltage[:600]
    full = acq.repair(v, method, 10)
    for cut in (1, 9, 10, 11, 250, 599):
        changed = v.copy()
        changed[cut:] = 1e6
        np.testing.assert_array_equal(
            acq.repair(changed, method, 10)[:cut],
            full[:cut],
        )


def test_linear_repair_charges_its_delay():
    v = record("baseline").voltage
    np.testing.assert_array_equal(acq.repair(v, "linear", 10)[10:], v[:-10])
    assert report.condition(P, "loss_1pct_linear").latency_samples() == 10
    assert report.condition(P, "loss_1pct_hold").latency_samples() == 0


def test_estimates_ignore_future_voltage():
    v = record("combined").voltage
    cut = 5000
    changed = v.copy()
    changed[cut:] = 0.1
    a, b = acq.estimates(v, 60), acq.estimates(changed, 60)
    for method in report.METHODS:
        np.testing.assert_array_equal(a[method][1][:cut], b[method][1][:cut])
        np.testing.assert_allclose(a[method][0][:cut], b[method][0][:cut], atol=1e-9)


@pytest.mark.parametrize("nominal", [50, 60])
def test_gap_recovery_equals_the_filter_memory(nominal):
    base = record("baseline", nominal=nominal, kind="clean")
    y0 = acq.hann3c(base.voltage, nominal)
    window = 3 * acq.FS // nominal
    lost = record("gap_late_none", nominal=nominal, kind="clean")
    y = acq.hann3c(lost.voltage, nominal)
    # Unavailable from the first lost sample until the filter forgets the gap.
    unavailable = np.flatnonzero(~y[1][window:]) + window
    np.testing.assert_array_equal(unavailable, np.arange(4000, 4200 + window))
    assert report.recovery(y, y0, 4200, P["recovery_hz"]) == window / 10
    held = record("gap_late_hold", nominal=nominal, kind="clean")
    y = acq.hann3c(held.voltage, nominal)
    assert 0 < report.recovery(y, y0, 4200, P["recovery_hz"]) <= window / 10


def test_score_against_hand_computed_values():
    valid = np.ones(6, dtype=bool)
    reference = np.full(6, 50.0)
    # Errors 3, -1, -1, 1 against 1, 1, 1, 1 inside the window [1, 5).
    y = np.array([99.0, 53, 49, 49, 51, 99])
    y0 = np.array([0.0, 51, 51, 51, 51, 0])
    row = report.score((y, valid), (y0, valid), reference, (1, 5), 0.95)
    assert (row["expected"], row["available"], row["common"]) == (4, 4, 4)
    assert row["eligible"]
    assert row["rmse"] == pytest.approx(math.sqrt(3), rel=1e-12)
    assert row["rmse_baseline"] == 1
    assert row["rmse_change"] == pytest.approx(math.sqrt(3) - 1, rel=1e-12)
    assert row["bias_change"] == -0.5
    # Changes 2, -2, -2, 0: the RMS is sqrt(3) and the mean magnitude 1.5.
    assert row["change_rms"] == pytest.approx(math.sqrt(3), rel=1e-12)


@pytest.mark.parametrize(("lost", "eligible"), [(5, True), (6, False)])
def test_registered_support_is_95_percent(lost, eligible):
    y, valid = np.full(100, 50.0), np.arange(100) >= lost
    full = np.ones(100, dtype=bool)
    row = report.score((y, valid), (y, full), y, (0, 100), P["min_support"])
    assert row["common"] == 100 - lost
    assert row["eligible"] is eligible
    assert math.isnan(row["rmse_change"]) is not eligible


def test_summary_against_a_hand_computed_bootstrap():
    # The count of block 3 in a resample of four is Binomial(4, 1/4), with
    # P(<=1) = 0.738, P(<=2) = 0.949 and P(<=3) = 0.996. The 97.5 percentile is
    # 3 and the 90 percentile 2, so a narrower interval changes the bounds.
    frame = pd.DataFrame(
        dict(
            nominal_hz=50,
            severity="tone",
            noise="clean",
            condition="x",
            method="m",
            window="primary",
            block=range(4),
            eligible=True,
            available=[10, 10, 10, 6],
            expected=10,
            rmse=[1.0, 2, 3, 6],
            rmse_baseline=[1.0, 1, 1, 5],
            rmse_change=[0.0, 0, 0, 4],
            bias_change=[-4.0, -4, -4, 0],
            change_rms=[8.0, 8, 8, 0],
        ),
    )
    row = report.summarize(frame, P, 4).iloc[0]
    assert (row.planned, row.eligible, row.availability) == (4, 4, 0.9)
    assert (row.rmse, row.rmse_baseline) == (3, 2)
    for name, expected in (
        ("rmse_change", (1, 0, 3)),
        ("bias_change", (-3, -4, -1)),
        ("change_rms", (6, 2, 8)),
    ):
        assert (row[name], row[f"{name}_lo"], row[f"{name}_hi"]) == expected
    # One unqualified block withholds the estimate and stays in the count.
    frame.loc[3, ["eligible", "rmse_change"]] = [False, math.nan]
    row = report.summarize(frame, P, 4).iloc[0]
    assert (row.planned, row.eligible) == (4, 3)
    assert math.isnan(row.rmse_change)


def test_missing_support_is_withheld_and_censored():
    base, dead = record("baseline"), record("dead_none")
    y0, y = (acq.estimates(r.voltage, 60) for r in (base, dead))
    for method in report.METHODS:
        row = report.score(y[method], y0[method], base.reference_hz, (3001, 8001), 0.95)
        assert row["expected"] == 5000
        assert not row["eligible"]
        assert math.isnan(row["rmse_change"])
        assert math.isnan(report.recovery(y[method], y0[method], 4200, 0.01))
    # The detector refuses the whole record, including samples before the loss.
    assert not y["crossing"][1].any()


def test_dead_channel_looks_available_after_hold():
    """Failure case: availability alone cannot reveal a dead held channel."""
    dead = record("dead_hold", "tone", 60, "clean")
    assert dead.observed[3001:].mean() < 0.21
    for _, valid in acq.estimates(dead.voltage, 60).values():
        assert valid[3001:].all()


def test_registered_ipdft_reports_valid_values_on_nan_frames():
    """Characterize legacy behaviour that the wrapper has to mask."""
    from openfreqbench.estimators.registry import EstimatorRegistry

    v = record("dead_none", "tone", 50, "clean").voltage
    y, valid = EstimatorRegistry.get("IpDFT")(
        config={"interpolation_policy": "hann-v1"},
    ).run_with_mask(v)
    assert valid[-1]
    # The first bin above 40 Hz, whatever the signal frequency.
    assert y[-1] == 5 * acq.FS / 1024
    assert not acq.ipdft(v)[1][-1]
    # The opt-in policy withdraws the frame and keeps the substitute value.
    y, valid = EstimatorRegistry.get("IpDFT")(
        config={
            "interpolation_policy": "hann-v1",
            "validity_policy": "in-band-v1",
        },
    ).run_with_mask(v)
    assert not valid[-1]
    assert y[-1] == 5 * acq.FS / 1024


def test_rectangular_225_window_has_ripple_on_a_clean_tone():
    """Explain why this study does not reuse demod20 as an estimator."""
    v = acq.waveform("tone", phase_draw(IDENTITY), 60, acq.labels())
    assert np.std(estimate(v, 200)[acq.EVENT :]) > 5
    y, valid = acq.hann3c(v, 60)
    np.testing.assert_allclose(y[valid], 60, atol=1e-9)


def test_paired_runner_accepts_repaired_voltage_with_a_separate_reference():
    def source(seed):
        r = record("combined", ident=[P["calibration_seed"], seed])
        return EventCase(
            "acquisition-282-v1",
            seed,
            acq.FS,
            60,
            0.3,
            np.arange(acq.N) / acq.FS,
            r.voltage,
            r.reference_hz,
        )

    methods = [
        BlockMethod("hann3c", "numpy", lambda v, fs, f: acq.hann3c(v, int(f))),
        BlockMethod("ipdft", "numpy", lambda v, fs, f: acq.ipdft(v)),
    ]
    trials = list(run_paired(source, methods, [0, 1]))
    assert [t.succeeded for t in trials] == [2, 2]
    assert trials[0].signal_sha256 != trials[1].signal_sha256
    r = record("loss_1pct_none")
    with pytest.raises(ValueError, match="nonfinite"):
        source(0).__class__(
            "x",
            0,
            acq.FS,
            60,
            0.3,
            np.arange(acq.N) / acq.FS,
            r.voltage,
            r.reference_hz,
        )


def test_physical_exchange_keeps_the_loss_mask_and_reference(tmp_path):
    r = record("loss_1pct_none")
    meta = PhysicalMetadata(
        domain=Domain.ANALYTICAL,
        unit="pu",
        phase_convention="sine_abc",
        magnitude="instantaneous",
        pu_base=1.0,
        source_revision=P["version"],
        source_sha256=report.PROTOCOL_SHA256,
        bus_id="synthetic",
        channels=("a",),
        clock="seconds_from_start",
        nominal_hz=60.0,
        event_times_s=(0.3,),
        solver_step_s=None,
        output_cadence_s=1 / acq.FS,
        resampling="none",
        uncertainty="synthetic",
        origin="synthetic",
        reference_kind=ReferenceKind.ANALYTICAL,
        reference_source="analytic phase derivative",
        transformations=tuple(P["chain"]),
    )
    time = np.arange(acq.N) / acq.FS
    path = tmp_path / "record.npz"
    save_record(
        path,
        PhysicalRecord(
            meta,
            time,
            np.nan_to_num(r.delivered)[:, None],
            r.reference_hz,
            r.observed,
            time,
        ),
    )
    loaded = load_record(path)
    np.testing.assert_array_equal(loaded.valid, r.observed)
    np.testing.assert_array_equal(loaded.reference, r.reference_hz)


@pytest.mark.parametrize(
    "bad",
    [
        {"jitter_us": -1},
        {"jitter_us": math.nan},
        {"drift_ppm": math.inf},
        {"clip_pu": 0},
        {"adc_bits": 1},
        {"loss_prob": 1},
        {"gap": (5, 5)},
        {"repair": "spline"},
    ],
)
def test_invalid_settings_are_rejected(bad):
    with pytest.raises(ValueError, match=r"must|Unknown"):
        acq.Acquisition(**bad)


def test_changed_protocol_is_rejected(tmp_path):
    copy = tmp_path / "p.json"
    copy.write_text(report.PROTOCOL.read_text(encoding="utf8").replace("60,", "61,", 1))
    with pytest.raises(ValueError, match="changed"):
        report.load_protocol(copy)


def test_reduced_study_is_labelled_and_reproducible(tmp_path, monkeypatch):
    small = P | dict(
        noise_kinds=["clean"],
        severities=["tone", "ramp"],
        conditions={
            k: P["conditions"][k]
            for k in ("baseline", "drift_100ppm", "repair_linear_only", "gap_late_hold")
        },
    )
    monkeypatch.setattr(report, "load_protocol", lambda: small)
    a = report.run("calibration", tmp_path / "a", blocks=2)
    report.run("calibration", tmp_path / "b", blocks=2)
    assert a["reduced"]
    assert a["checks_passed"]
    assert (tmp_path / "a/manifest.json").read_bytes() == (
        tmp_path / "b/manifest.json"
    ).read_bytes()
    with pytest.raises(ValueError, match="registered range"):
        report.run("calibration", tmp_path / "c", blocks=61)


@pytest.mark.parametrize(("ppm", "early"), [(-100, True), (100, False)])
def test_event_shift_moves_only_an_early_event_sample(ppm, early):
    spec = acq.Acquisition(drift_ppm=ppm)
    offset = acq.clock_offset(spec, IDENTITY)
    shift = extra.event_shift(0.5, 60, offset)
    np.testing.assert_array_equal(np.flatnonzero(shift), [acq.EVENT] if early else [])
    kept = acq.acquire("composite", 0.5, 60, shift, spec, IDENTITY).voltage[acq.EVENT]
    # 100 ppm over 0.3 s is 30 microseconds.
    turn = 2 * math.pi * 60 * ppm * 0.3e-6
    after = 0.75 * math.sin(0.5 + math.pi / 4 + turn) + 0.15
    assert kept == pytest.approx(after, abs=2e-4)


def test_spread_reports_the_block_behind_the_mean():
    trials = pd.DataFrame(
        dict(
            nominal_hz=60,
            severity="ramp",
            noise="clean",
            condition="x",
            method="m",
            window="primary",
            block=range(4),
            eligible=True,
            change_rms=[1.0, 2, 3, 94],
            rmse_baseline=[7.0, 1, 1, 1],
        ),
    )
    row = extra.spread(trials).iloc[0]
    assert (row.change_rms_mean, row.change_rms_median) == (25, 2.5)
    assert (row.change_rms_max, row.max_block) == (94, 3)
    assert row.change_rms_mean_without_max == 2
    assert (row.rmse_baseline_max, row.rmse_baseline_max_block) == (7, 0)


def test_supplement_rejects_a_run_that_differs_from_the_manifest(tmp_path):
    (tmp_path / "result.json").write_text("{}", encoding="utf8")
    with pytest.raises(ValueError, match="committed manifest"):
        extra.check_run(tmp_path)


def test_recorded_supplement_matches_the_frozen_table_and_the_note():
    folder = report.PROTOCOL.parents[1]
    primary = pd.read_csv(extra.EVIDENCE / "primary.csv")
    stored = folder / "evidencia/acquisition282-suplemento"
    assert (stored / "tables.md").read_text(encoding="utf8") == extra.tables(
        primary,
    )
    note = (folder / "ADQUISICION282.md").read_text(encoding="utf8")
    for severity in ("ramp", "composite"):
        assert extra.markdown(primary, severity, extra.GAUSSIAN) in note
    frozen = primary.set_index(report.CELL).change_rms
    for name, column in (
        ("event_sample.csv", "change_rms"),
        ("spread.csv", "change_rms_mean"),
    ):
        table = pd.read_csv(stored / name).set_index(report.CELL)[column]
        assert table.index.is_unique
        np.testing.assert_allclose(table, frozen.loc[table.index], rtol=1e-5)


def test_recorded_confirmation_matches_the_protocol():
    folder = report.PROTOCOL.parents[1] / "evidencia/acquisition282"
    result = json.loads((folder / "result.json").read_text(encoding="utf8"))
    assert result["protocol_sha256"] == report.PROTOCOL_SHA256
    assert (result["split"], result["blocks"]) == ("confirmation", P["blocks"])
    assert not result["reduced"]
    checks = pd.read_csv(folder / "analytic.csv")
    assert len(checks) == 38
    assert checks.passed.all()
    cells = pd.read_csv(folder / "primary.csv")
    assert len(cells) == 2 * 3 * 4 * len(NAMES) * 3
    assert not cells.duplicated(report.CELL).any()
    withheld = cells[cells.eligible < P["blocks"]]
    assert set(withheld.condition) == {"loss_1pct_none", "gap_late_none", "dead_none"}
    assert withheld.rmse_change.isna().all()
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
    for name in ("primary.csv", "recovery.csv", "analytic.csv", "anchor.csv"):
        assert report.file_hash(folder / name) == manifest[name]
