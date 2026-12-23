"""Independent checks for shared-support negative controls in research-v1."""

from dataclasses import replace
import math

import numpy as np
import pytest

from openfreqbench.application.research import observations
from openfreqbench.application.research_types import CASES, Trial
from openfreqbench.metrics.research_controls import control_rows, summarize_controls


def _trial(scenario=CASES[0], seed=0):
    time, voltage, reference, digest = observations(scenario, seed)
    return Trial(
        scenario,
        seed,
        digest,
        time,
        voltage,
        reference,
        np.tile(reference, (3, 1)),
        (None, None, None),
    )


def _select(rows, window, baseline):
    (row,) = (r for r in rows if r["window"] == window and r["baseline"] == baseline)
    return row


def test_half_open_event_edges_and_only_the_pre_event_anchor():
    trial = _trial()
    candidate = trial.predictions[0]
    candidate[4998:5000] = [54.0, 60.125]
    candidate[[5000, 5166, 5167, 5999]] += [1, 2, 3, 4]
    candidate[[6000, 6499, 10_000]] += 100
    candidate[[6500, 9999]] += [5, 6]
    before = trial.predictions.copy()
    rows = control_rows(trial, "streaming")
    np.testing.assert_array_equal(trial.predictions, before)
    assert len(rows) == 6
    for window, start, stop, squared in (
        ("1cy", 0, 167, 5),
        ("100ms", 0, 1000, 30),
        ("150-500ms", 1500, 5000, 61),
    ):
        count = stop - start
        actual = 1000 * math.sqrt(squared / count)
        for name, bias in (("nominal_hz", 0), ("frozen_candidate", 125)):
            row = _select(rows, window, name)
            # Ramp slope is -0.2 mHz per sample. Sum squares in mHz directly.
            target = math.sqrt(
                sum((bias + i / 5) ** 2 for i in range(start, stop)) / count,
            )
            assert row["expected"] == row["common"] == count
            assert row["candidate_mhz"] == pytest.approx(actual)
            assert row["baseline_mhz"] == pytest.approx(target)
            assert row["delta_mhz"] == pytest.approx(actual - target)


@pytest.mark.parametrize(
    ("mode", "anchor"),
    [("offline", 61.0), ("streaming", np.nan), ("streaming", np.inf)],
)
def test_no_lookahead_or_substitution_when_freezing_is_impossible(mode, anchor):
    trial = _trial()
    trial.predictions[0, 4999] = anchor
    rows = control_rows(trial, mode)
    summary = summarize_controls(rows, [trial.scenario], [0])
    for window in ("1cy", "100ms", "150-500ms"):
        frozen = _select(rows, window, "frozen_candidate")
        assert frozen["baseline_mhz"] is None and frozen["delta_mhz"] is None
        assert frozen["reason"]
        assert _select(summary, window, "frozen_candidate")["status"] == "withheld"
        assert _select(summary, window, "nominal_hz")["status"] == "diagnostic"


def test_selective_missingness_reverses_the_effect_even_at_95_percent():
    trial = _trial()
    trial.predictions[0, 5950:6000] += 1
    full = control_rows(trial, "streaming")
    # The three estimators and the target lose disjoint sets of difficult points.
    trial.predictions[0, 5950:5960] = np.nan
    trial.predictions[1, 5960:5970] = np.nan
    trial.predictions[2, 5970:5980] = np.nan
    trial.reference[5980:6000] = np.nan
    partial = control_rows(trial, "streaming")
    summary = summarize_controls(partial, [trial.scenario], [0])
    trial.predictions[1, 5949] = np.nan
    below = summarize_controls(control_rows(trial, "streaming"), [trial.scenario], [0])
    for name in ("nominal_hz", "frozen_candidate"):
        assert _select(full, "100ms", name)["delta_mhz"] > 0
        row = _select(summary, "100ms", name)
        assert row["min_coverage"] == 0.95 and row["status"] == "diagnostic"
        assert row["delta_mhz"] == pytest.approx(-math.sqrt(949 * 1899 / 6) / 5)
        assert _select(below, "100ms", name)["status"] == "withheld"
        assert _select(below, "1cy", name)["status"] == "diagnostic"


def test_block_interval_preserves_pairing_and_equal_trial_weights():
    rows = []
    seeds = list(range(60))
    unit = 1000 / 128
    for seed in seeds:
        trial = _trial(CASES[1], seed)
        # Large, correlated offsets cancel within the pair. The first 20 trials
        # have +1 unit of effect at 95% coverage, the rest -1 at full coverage.
        trial.predictions[0, 5000:] += (seed + 1) / 128
        trial.predictions[0, 4999] += (seed if seed < 20 else seed + 2) / 128
        if seed < 20:
            trial.predictions[2, 5000:5750] = np.nan
        rows.extend(control_rows(trial, "streaming"))

    def frozen(records, plan):
        result = summarize_controls(records, [CASES[1]], plan)
        return _select(result, "steady", "frozen_candidate")

    row = frozen(rows[::-1], seeds)
    assert row["status"] == "ok" and row["eligible"] == 60
    assert row["candidate_mhz"] == pytest.approx(30.5 * unit)
    assert row["delta_mhz"] == pytest.approx(-unit / 3)
    # Positive block counts follow Binomial(60, 1/3). Its 2.5% and 97.5%
    # quantiles are 13 and 27, also attained by the fixed 10,000 draws.
    assert row["low_mhz"] == pytest.approx((2 * 13 - 60) * unit / 60)
    assert row["high_mhz"] == pytest.approx((2 * 27 - 60) * unit / 60)
    short = [r for r in rows if r["seed"] < 59]
    diagnostic = frozen(short, seeds[:-1])
    assert diagnostic["status"] == "diagnostic"
    assert diagnostic["low_mhz"] is diagnostic["high_mhz"] is None
    missing = frozen(short, seeds)
    assert missing["status"] == "withheld" and missing["eligible"] == 59
    assert missing["delta_mhz"] is missing["low_mhz"] is missing["high_mhz"] is None


def test_mixing_a_single_other_waveform_contaminates_the_whole_realization():
    first, second = _trial(), _trial(seed=1)
    rows = control_rows(first, "streaming")
    # One late-window score came from the second input but carries the first
    # seed. Neither seed counts as an independent observation in this block.
    mixed = control_rows(replace(second, seed=0), "streaming")
    rows = [r for r in rows if r["window"] != "150-500ms"]
    rows.extend(r for r in mixed if r["window"] == "150-500ms")
    rows.extend(control_rows(second, "streaming"))
    summary = summarize_controls(rows, [first.scenario], [0, 1])
    assert all(r["status"] == "withheld" and r["eligible"] == 0 for r in summary)
    assert all("duplicate_input" in r["reason"] for r in summary)


@pytest.mark.parametrize("anchor", [0.0, 1e300, 1e308])
def test_extreme_anchor_never_invalidates_the_nominal_contrast(anchor):
    trial = _trial(CASES[1])
    trial.predictions[0, 4999] = anchor
    rows = control_rows(trial, "streaming")
    summary = summarize_controls(rows, [trial.scenario], [0])
    nominal = _select(summary, "steady", "nominal_hz")
    assert nominal["status"] == "diagnostic" and nominal["delta_mhz"] == 0
    frozen = _select(summary, "steady", "frozen_candidate")
    if anchor == 1e308:
        assert frozen["status"] == "withheld" and frozen["delta_mhz"] is None
    else:
        assert frozen["delta_mhz"] == pytest.approx(-1000 * abs(anchor - 60))


def test_clock_only_prediction_can_beat_both_controls_without_measuring_voltage():
    # A public event schedule is enough to win on this waveform. The difference
    # cannot establish information age, acquisition latency or voltage tracking.
    trial = _trial()
    trial.predictions[0] = 60 - 2 * np.clip(trial.time - 0.5, 0, 1)
    rows = control_rows(trial, "streaming")
    assert all(r["candidate_mhz"] < 1e-9 and r["delta_mhz"] < 0 for r in rows)
