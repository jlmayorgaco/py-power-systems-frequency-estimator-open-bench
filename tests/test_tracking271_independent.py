"""Independent waveform and causal timing checks for tracking-271-v1."""

import math

import numpy as np
import pytest
from scripts import tracking271 as study
from scripts.tracking271 import crossing, signal

FS = 10_000
N = 8500
CASES = (
    "fixed_sag",
    "offset_minus",
    "offset_plus",
    "ramp_minus",
    "ramp_plus",
    "step_minus",
    "step_plus",
)


@pytest.mark.parametrize("seed", [271000, 271007])
@pytest.mark.parametrize("nominal", [50, 60])
def test_continuous_phase_by_integrating_each_sampling_interval(seed, nominal):
    # One PCG64 draw sequence per block, including for cases with no offset.
    rng = np.random.Generator(np.random.PCG64(seed))
    start = int(rng.integers(2500, 3501))
    phase = rng.uniform(-math.pi, math.pi)
    offset = rng.uniform(0.35, 0.90)
    slope = rng.uniform(1, 4)
    step = rng.uniform(0.4, 1.2)
    noise = rng.standard_normal(N) * 0.002
    k = np.arange(N)
    for case in CASES:
        t, voltage, reference, onset = signal(seed, nominal, case)
        assert onset == start
        np.testing.assert_array_equal(t, k / FS)
        sign = -1 if case.endswith("minus") else 1
        target = np.full(N, float(nominal))
        amplitude = np.ones(N)
        if case.startswith("offset"):
            target += sign * offset
        elif case.startswith("ramp"):
            target[start:] += sign * slope * np.arange(N - start) / FS
        elif case.startswith("step"):
            target[start:] += sign * step
        else:
            amplitude[start:] = 0.75
        np.testing.assert_allclose(reference, target, atol=1e-12, rtol=0)

        # Integrate a linear ramp by trapezoids. For a right-continuous step
        # the interval ending at onset still has the old frequency throughout.
        rate = target[:-1]
        if case.startswith("ramp"):
            rate = (rate + target[1:]) / 2
        # Sum the small departures separately from the exact integer carrier.
        cycles = (nominal * k + np.r_[0, np.cumsum(rate - nominal)]) / FS
        expected = amplitude * np.cos(phase + 2 * np.pi * cycles) + noise
        np.testing.assert_allclose(voltage, expected, atol=2e-12, rtol=0)
        for i in (start - 1, start, start + 1, N - 1):
            angle = phase + 2 * math.pi * math.fsum(rate[:i]) / FS
            exact = amplitude[i] * math.cos(angle) + noise[i]
            assert voltage[i] == pytest.approx(exact, abs=2e-13)


def test_strict_arming_chatter_fractional_periods_and_no_clipping():
    # Touching -0.25 cannot arm. The small rebound at 7 is chatter.
    # Real roots in sample units are 4.75, 9.25 and 14, detected at 5, 10, 14.
    v = np.array(
        [
            0.8,
            -0.25,
            0.2,
            -0.6,
            -0.3,
            0.1,
            -0.1,
            0.3,
            -0.5,
            -0.15,
            0.45,
            -0.25,
            0.25,
            -0.7,
            0.0,
            0.0,
            0.4,
        ],
    )
    t = np.arange(v.size) / FS
    prediction, physical, emitted = crossing(t, v)
    for series in (prediction, physical, emitted):
        assert np.isnan(series[:10]).all()
    for span, period, midpoint, detected in (
        (slice(10, 14), 4.5, 7.0, 10),
        (slice(14, 17), 4.75, 11.625, 14),
    ):
        np.testing.assert_allclose(prediction[span], FS / period, rtol=1e-12)
        np.testing.assert_allclose(physical[span], midpoint / FS, rtol=1e-12)
        np.testing.assert_array_equal(emitted[span], t[detected])


def test_unarmed_waveform_and_single_crossing_cannot_seed_a_measurement():
    chatter = np.tile([-0.25, 0.25], 1000)
    v = np.r_[chatter, -0.3, 0.3, chatter]
    for series in crossing(np.arange(v.size) / FS, v):
        assert series.shape == v.shape and np.isnan(series).all()


def test_identical_periods_refresh_measurement_time_and_holds_preserve_age():
    # Rising edges every 200 samples. The second root at 299.5 makes the
    # period midpoint 199.5, while the estimator reports it on sample 300.
    v = np.tile(np.repeat([-1.0, 1.0], 100), 4)
    t = np.arange(v.size) / FS
    prediction, physical, emitted = crossing(t, v)
    for series in (prediction, physical, emitted):
        assert np.isnan(series[:300]).all()
    np.testing.assert_allclose(prediction[300:], 50, rtol=1e-12)
    for i in (300, 500, 700):
        block = slice(i, i + 200)
        np.testing.assert_array_equal(emitted[block], t[i])
        np.testing.assert_allclose(
            physical[block],
            (i - 100.5) / FS,
            atol=1e-14,
            rtol=0,
        )
    age = t[300:700] - physical[300:700]
    assert age.mean() == pytest.approx(0.020)
    assert age.min() == pytest.approx(0.01005)
    assert age.max() == pytest.approx(0.02995)


@pytest.mark.parametrize("case", ["fixed_sag", "step_plus", "ramp_minus"])
def test_prefix_invariance_at_acquisition_event_and_window_edges(case):
    t, voltage, _, onset = signal(271003, 60, case)
    original = voltage.copy()
    streams = crossing(t, voltage)
    np.testing.assert_array_equal(voltage, original)
    first = np.flatnonzero(np.isfinite(streams[0]))[0]
    for stop in (
        1,
        first,
        first + 1,
        onset,
        onset + 1,
        onset + 200,
        onset + 1500,
        onset + 5000,
    ):
        prefix = crossing(t[:stop].copy(), voltage[:stop].copy())
        for partial, full in zip(prefix, streams, strict=True):
            np.testing.assert_array_equal(partial, full[:stop])


@pytest.mark.parametrize("nominal", [50.0, 60.0])
@pytest.mark.parametrize("direction", [-1, 1])
def test_recovery_includes_endpoint_but_not_the_next_float(nominal, direction):
    target = np.full(200, nominal)
    exact = target + direction * 0.1
    assert study._streak(exact, target) == 0
    assert study._streak(np.nextafter(exact, direction * np.inf), target) is None


def test_streak_cannot_bridge_a_gap_or_use_samples_outside_the_horizon():
    reference = np.full(5000, 60.0)
    estimate = reference.copy()
    estimate[199::200] = np.nan
    assert study._streak(estimate, reference) is None
    estimate[-1] = 60.0
    assert study._streak(estimate, reference) == 480.0


def test_selective_support_and_frozen_age_on_integer_window_boundaries(monkeypatch):
    # Onset 2902 is prone to a one-sample boundary error with float masks.
    event = 2902
    t = np.arange(N) / FS
    target = np.where(np.arange(N) < event, 60.0, 61.0)
    x = np.where(np.arange(N) < event, 60.125, 61.125)
    x[:300] = np.nan
    x[event : event + 10] = 67
    x[event + np.array([200, 1499, 5000])] = 99
    monkeypatch.setattr(study, "signal", lambda *_: (t, np.zeros(N), target, event))
    monkeypatch.setattr(study, "crossing", lambda *_: (x, t - 0.020, t))

    def score():
        rows = study.trial(271005, 60, "step_plus")
        return {(r["window"], r["method"]): r for r in rows}

    full = score()
    assert full["onset", "crossing"]["rmse_mhz"] > full["onset", "nominal"]["rmse_mhz"]
    x[event : event + 10] = np.nan
    partial = score()
    assert partial["onset", "crossing"]["acquisition_ms"] == pytest.approx(30)
    assert partial["onset", "frozen"]["age_ms"] == pytest.approx(30.55)
    assert partial["late", "frozen"]["age_ms"] == pytest.approx(345.05)
    assert partial["late", "nominal"]["age_ms"] is None
    for method, error in (("nominal", 1000), ("frozen", 875), ("crossing", 125)):
        onset, late = partial["onset", method], partial["late", method]
        assert onset["expected"] == 200 and onset["common"] == 190
        assert late["expected"] == late["common"] == 3500
        assert onset["rmse_mhz"] == late["rmse_mhz"] == error
    x[event + 10] = np.nan
    below = score()
    assert all(
        not r["eligible"] and r["rmse_mhz"] is None
        for (w, _), r in below.items()
        if w == "onset"
    )
    assert below["late", "crossing"]["eligible"]
    x[event - 1] = np.nan
    assert all(not r["eligible"] and r["common"] == 0 for r in score().values())


def _artificial_blocks():
    # Synthetic scores only. The confirmation waveforms are never generated.
    rows = []
    for seed in range(271100, 271160):
        for nominal in (50, 60):
            for case_index, case in enumerate(CASES):
                for window, expected in (("late", 3500), ("onset", 200)):
                    # Balanced cell offsets cancel exactly only within each block.
                    difference = (nominal - 55) * 10 + (2 * case_index - 7) * 5
                    difference += 61 if seed == 271159 else 1
                    if case == "fixed_sag" or window == "onset":
                        difference = 5000
                    common = expected * 19 // 20 if seed == 271159 else expected
                    for method, error in (
                        ("crossing", 100 + difference),
                        ("nominal", 100),
                        ("frozen", 2000),
                    ):
                        rows.append(
                            dict(
                                seed=seed,
                                nominal_hz=nominal,
                                case=case,
                                window=window,
                                method=method,
                                event_sample=3000,
                                expected=expected,
                                valid=common if method == "crossing" else expected,
                                common=common,
                                eligible=True,
                                rmse_mhz=float(error),
                                age_ms=None if method == "nominal" else 25.0,
                                acquisition_ms=30.0 if method == "crossing" else None,
                                settling_start_ms=None,
                            ),
                        )
    return rows


def test_primary_interval_resamples_blocks_and_withholds_after_one_missing_cell():
    rows = _artificial_blocks()
    primary = study.summarize(rows[::-1], "confirmation")["primary"]
    assert primary["eligible"] == primary["planned"] == 60
    # 59 effects of 1 mHz and one of 61. The bootstrap mean is one plus the
    # number of rare blocks drawn, with Binomial(60, 1/60) quantiles 0 and 3.
    assert primary["delta_mhz"] == pytest.approx(2)
    assert primary["ci95_mhz"] == pytest.approx([1, 4])
    for row in rows:
        if (row["seed"], row["nominal_hz"], row["case"], row["window"]) == (
            271159,
            60,
            "step_plus",
            "late",
        ):
            row.update(common=3324, eligible=False, rmse_mhz=None)
            if row["method"] == "crossing":
                row["valid"] = 3324
    missing = study.summarize(rows, "confirmation")["primary"]
    assert missing["eligible"] == 59
    assert missing["delta_mhz"] is missing["ci95_mhz"] is None


def test_frozen_failure_invalidates_the_shared_block_and_counts_missing_metadata():
    rows = _artificial_blocks()
    cell = {"nominal_hz": 50, "case": "ramp_plus", "window": "late"}
    for row in rows:
        if row["seed"] == 271110 and all(row[k] == v for k, v in cell.items()):
            if row["method"] == "frozen":
                row.update(eligible=False, rmse_mhz=None, age_ms=None)
            elif row["method"] == "crossing":
                row.update(acquisition_ms=None, settling_start_ms=7.5)
    report = study.summarize(rows, "confirmation")
    primary = report["primary"]
    assert primary["eligible"] == 59
    assert primary["delta_mhz"] is primary["ci95_mhz"] is None
    cells = {
        item["method"]: item
        for item in report["cells"]
        if all(item[k] == v for k, v in cell.items())
    }
    assert cells["frozen"]["age_observed"] == 59
    assert cells["crossing"]["acquisition_observed"] == 59
    assert cells["crossing"]["settled"] == 1
    assert cells["crossing"]["settling_start_ms"] == 7.5
