"""Kalman capture with matched and off-nominal startup (#279).

The archived losses are characterizations of the shipped filters with a study
configuration. They are not a specification of desired behaviour.
"""

from __future__ import annotations

import math
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from scipy.stats import binomtest
from scripts import (
    capture279 as study,
    capture279_posthoc as posthoc,
    ukf_decimal279 as decimal_ukf,
)
from scripts.kalman212 import inputs as inputs212

from openfreqbench.estimators.registry import EstimatorRegistry

TRUTH = 59.5
N = study.N


def flat(hz: float = TRUTH) -> tuple[Any, Any]:
    """Perfect output: valid from the end of the startup."""
    valid = np.arange(N) >= study.STARTUP
    return np.full(N, hz), valid


def score(hz: Any, valid: Any) -> study.Row:
    return study.score(hz, valid, TRUTH)


# Protocol and inputs.


def test_constants_are_the_registered_ones() -> None:
    study.check_protocol()
    cfg, filters = study.CFG, study.CFG["filters"]
    assert (cfg["input"]["fs_hz"], cfg["input"]["samples"]) == (study.FS, study.N)
    assert study.BLOCKS == cfg["input"]["blocks_per_stratum"] == 60
    assert list(study.NOMINALS) == cfg["input"]["nominal_hz"]
    assert list(study.NOISES) == cfg["input"]["noise"]
    assert list(study.METHODS) == filters["methods"]
    assert list(study.ARMS) == list(filters["arms"])
    assert {k: list(v) for k, v in study.TUNED.items()} == filters["tuned_pair"]
    assert list(study.STARTS) == list(filters["initial_state"])
    assert f"[{study.CONFIRMATION}, stratum, block]" in cfg["input"]["draws"]
    assert f"default_rng({study.BOOTSTRAP_SEED})" in cfg["statistics"]["paired_rmse"]


def test_protocol_lock_detects_an_edit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    copy = tmp_path / "p.json"
    text = study.PROTOCOL.read_text(encoding="utf8")
    copy.write_text(text.replace("at most 5 Hz", "at most 6 Hz"), encoding="utf8")
    monkeypatch.setattr(study, "PROTOCOL", copy)
    with pytest.raises(ValueError, match="protocol changed"):
        study.check_protocol()


def test_strata_partition_phase_and_peak() -> None:
    draws = [study.draw(study.DEVELOPMENT, s, b) for s in range(12) for b in range(20)]
    for i, d in enumerate(draws):
        stratum = i // 20
        assert math.floor((d.phase + math.pi) / (math.pi / 2)) == stratum // 3
        assert math.floor((d.peak - 0.65) / 0.2) == stratum % 3
    assert len({d.phase for d in draws}) == len(draws)


def test_signal_is_the_registered_tone_and_noise() -> None:
    d = study.draw(study.DEVELOPMENT, 5, 0)
    t = np.arange(N) / 10_000
    for nominal in (50, 60):
        clean = study.signal(d, nominal, "clean")
        expected = d.peak * np.sin(d.phase + 2 * np.pi * (nominal - 0.5) * t)
        assert clean == pytest.approx(expected, abs=1e-12)
        noise = study.signal(d, nominal, "snr40") - clean
        assert 20 * math.log10(d.peak / math.sqrt(2) / noise.std()) == pytest.approx(
            40,
            abs=0.3,
        )


# Arms.


@pytest.mark.parametrize("method", study.METHODS)
def test_original_arm_is_the_registered_estimator(method: str) -> None:
    """Bit-identical where the start is 60 Hz, and different where it is 50 Hz."""
    d = study.draw(study.DEVELOPMENT, 7, 0)
    for nominal, start in ((50, "off"), (60, "matched"), (60, "off")):
        v = study.signal(d, nominal, "snr40")[:1_000]
        plain: Any = EstimatorRegistry.build(method, {})
        expected = [plain.update(float(x), i / 10_000) for i, x in enumerate(v)]
        out = study.arm_output(method, "original", start, nominal, v, None)
        same = (
            out.hz.tobytes() == np.array([e.frequency_hz for e in expected]).tobytes()
        )
        assert same == (study.start_hz(nominal, start) == 60.0)
        if same:
            assert out.valid.tolist() == [e.valid for e in expected]


@pytest.mark.parametrize("method", study.METHODS)
def test_arms_reproduce_the_archived_scores(method: str) -> None:
    """Defaults and study arms give the scores frozen by #212."""
    names = {"original": "default", "tuned": "tuned_legacy"}
    archive = {
        (r["nominal"], r["arm"]): r
        for r in study.read_csv(study.ARCHIVE / "results.csv.gz")
        if (r["seed"], r["slope"], r["noise"], r["method"])
        == ("512600", "0", "snr40", method)
    }
    for nominal, start, arms in (
        (60, "matched", study.ARMS),
        (50, "off", ("tuned_rms",)),
    ):
        v = inputs212(nominal, 0, "snr40", 512600)[0]
        rms = study.rms_amplitude(v, nominal)
        for arm in arms:
            row = archive[str(nominal), names.get(arm, arm)]
            out = study.arm_output(method, arm, start, nominal, v, rms)
            got = study.score(out.hz, out.valid, nominal - 0.5)
            assert got["valid"] == int(row["valid"])
            assert got["rmse_hz"] == pytest.approx(float(row["rmse_hz"]), rel=1e-5)
            assert got["peak_hz"] == pytest.approx(float(row["peak_hz"]), rel=1e-5)


def test_initial_state_changes_only_the_frequency() -> None:
    assert [study.start_hz(n, s) for n in (50, 60) for s in study.STARTS] == [
        50.0,
        60.0,
        60.0,
        50.0,
    ]
    with pytest.raises(ValueError, match="initial state"):
        study.start_hz(50, "other")


def test_true_state_predicts_the_first_sample() -> None:
    """With the true phase, frequency and peak every linearized innovation is zero."""
    v = 0.9 * np.sin(1.1 + 2 * np.pi * TRUTH * np.arange(3) / 10_000)
    out = study.track("EKF_Freq", (0.25, 0.01), v, np.full(3, 0.9), TRUTH, 1.1)
    assert out.hz == pytest.approx([TRUTH] * 3, abs=1e-9)


def test_50_hz_record_with_the_shipped_60_hz_state() -> None:
    """The shipped start is 10 Hz away. This record is captured from both states."""
    d = study.draw(study.DEVELOPMENT, 4, 0)
    v = study.signal(d, 50, "clean")
    rms = study.rms_amplitude(v, 50)
    outs = {
        s: study.arm_output("UKF", "tuned_rms", s, 50, v, rms) for s in study.STARTS
    }
    assert abs(outs["off"].hz[0] - 60) < abs(outs["off"].hz[0] - 50)
    assert abs(outs["matched"].hz[0] - 50) < abs(outs["matched"].hz[0] - 60)
    for out in outs.values():
        assert study.score(out.hz, out.valid, 49.5)["captured"] == 1
        assert not out.valid[: study.STARTUP].any()


# Archived losses.


@pytest.mark.parametrize("seed", ["512619", "512641"])
def test_archived_loss_is_a_startup_loss(seed: str) -> None:
    rows = study.known_rows()
    assert {r["seed"] for r in rows} == {"512619", "512641"}
    assert {r["nominal"] for r in rows} == {"60"}
    row = next(
        r for r in rows if (r["seed"], r["slope"], r["noise"]) == (seed, "0", "clean")
    )
    # The hash depends on the last bit of the platform sine. The numbers below do not.
    found = study.known_failure(row, exact=False)
    archived = next(
        r
        for r in study.read_csv(study.ARCHIVE / "diagnostic.csv")
        if (r["seed"], r["slope"], r["noise"], r["q"]) == (seed, "0", "clean", "0.25")
    )
    assert found["scored_min_hz"] == pytest.approx(float(archived["min_hz"]), abs=1e-4)
    assert found["scored_max_hz"] == pytest.approx(float(archived["max_hz"]), abs=1e-3)
    assert found["peak_pu"] == pytest.approx(float(archived["peak_pu"]), rel=1e-12)
    assert found["max_difference_hz"] < 1e-3
    assert found["leaves_band_ms"] < 1000 / 60
    assert found["shipped_sound"] == 1
    assert found["min_innovation_variance"] >= 0.01
    assert min(found["min_variance"], found["min_determinant"]) > 0
    errors = ("weight_sum_error", "mean_error", "covariance_error")
    assert max(found[name] for name in errors) < 1e-35
    assert found["capture_50_digits"] == found["capture_none"] == 0
    assert found["capture_true_state"] == 1
    assert found["cause"] == "initialization"


def test_known_failure_refuses_another_input() -> None:
    row = {**study.known_rows()[0], "seed": "512620"}
    with pytest.raises(ValueError, match="differs from the archived"):
        study.known_failure(row)


def test_decimal_sine_and_amplitude() -> None:
    from decimal import Decimal, localcontext

    with localcontext() as context:
        context.prec = decimal_ukf.DIGITS
        for x in (-7.0, -0.3, 0.0, 1.0, 3.2, 40.0):
            assert float(decimal_ukf.sine(Decimal(x))) == pytest.approx(
                math.sin(x),
                abs=1e-14,
            )
    v = np.random.default_rng(1).normal(size=400)
    peak = [float(a) for a in decimal_ukf.previous_cycle_peak(v, 167)]
    assert peak == pytest.approx(study.rms_amplitude(v, 60).tolist(), rel=1e-9)
    changed = v.copy()
    changed[300] += 5
    assert decimal_ukf.previous_cycle_peak(changed, 167)[:301] == (
        decimal_ukf.previous_cycle_peak(v, 167)[:301]
    )


# Definitions.


def test_capture_needs_every_scored_sample() -> None:
    hz, valid = flat()
    assert score(hz, valid)["captured"] == 1
    for index, expected in ((1_999, 1), (2_000, 0), (3_500, 0), (4_999, 0)):
        mask = valid.copy()
        mask[index] = False
        assert score(hz, mask)["captured"] == expected
        moved = hz.copy()
        moved[index] = np.nan
        assert score(moved, valid)["captured"] == expected


@pytest.mark.parametrize("sign", [-1, 1])
def test_capture_band_is_five_hertz_inclusive(sign: int) -> None:
    for error, expected in ((5.0, 1), (5.001, 0)):
        hz, valid = flat()
        hz[3_000] = TRUTH + sign * error
        assert score(hz, valid)["captured"] == expected


def test_capture_time_is_the_start_of_the_final_stretch() -> None:
    hz, valid = flat()
    assert score(hz, valid)["capture_ms"] == 33.3
    hz[1_000:1_100] = 70.0
    assert score(hz, valid)["capture_ms"] == 110.0
    hz[-1] = 70.0
    assert score(hz, valid)["capture_ms"] is None


def test_first_usable_needs_200_consecutive_valid_samples() -> None:
    hz, valid = flat(TRUTH + 0.5)
    assert score(hz, valid)["usable_ms"] is None
    assert score(hz, valid)["usable_wide_ms"] == 33.3
    hz[600:799] = TRUTH + 0.0999
    assert score(hz, valid)["usable_ms"] is None
    hz[799] = TRUTH - 0.0999
    assert score(hz, valid)["usable_ms"] == 60.0
    mask = valid.copy()
    mask[700] = False
    assert score(hz, mask)["usable_ms"] is None
    hz[700] = TRUTH + 0.1001
    assert score(hz, valid)["usable_ms"] is None


def test_loss_after_a_usable_result_is_reported() -> None:
    hz, valid = flat()
    assert score(hz, valid)["lost_after"] == 0
    mask = valid.copy()
    mask[1_500] = False
    out = score(hz, mask)
    assert (out["usable_ms"], out["lost_after"], out["captured"]) == (33.3, 1, 1)
    hz[1_500] = TRUTH + 6
    assert score(hz, valid)["lost_after"] == 1
    assert score(np.full(N, 70.0), valid)["lost_after"] == 0


def test_abstention_and_wrong_valid_durations() -> None:
    hz, valid = flat()
    out = score(hz, valid)
    assert (out["abstention_ms"], out["wrong_valid_ms"]) == (0, 0)
    mask = valid.copy()
    mask[1_900:2_050] = False
    mask[4_000:4_020] = False
    hz[3_000:3_030] = TRUTH + 6
    hz[:333] = 100.0
    out = score(hz, mask)
    assert out["abstention_ms"] == 17.0
    assert out["longest_abstention_ms"] == 15.0
    assert out["abstention_scored_ms"] == 7.0
    assert out["wrong_valid_ms"] == 3.0
    assert out["valid"] == 2_930
    silent = score(np.full(N, 20.0), np.zeros(N, dtype=bool))
    assert silent["abstention_ms"] == (N - 333) / 10
    assert silent["rmse_hz"] is None
    assert silent["captured"] == 0


@pytest.mark.parametrize(
    ("hz", "expected"),
    [
        (20.0, "low"),
        (160.0, "high"),
        (50.0, "false"),
        (57.0, "recovered"),
        (np.nan, "nonfinite"),
    ],
)
def test_trajectory_class_uses_the_tail(hz: float, expected: str) -> None:
    trace = np.full(N, 30.0)
    trace[4_000:] = hz
    assert study.trajectory_class(trace, TRUTH) == expected


def test_paired_error_uses_the_shared_support() -> None:
    hz, valid = flat(TRUTH + 1)
    other, mask = flat(TRUTH + 2)
    hz[2_000:2_100] = 79.0
    mask[2_000:2_100] = False
    a, b = study.Output(hz, valid, True), study.Output(other, mask, True)
    assert study.shared_rmse(a, b, TRUTH) == pytest.approx(
        {"shared": 2_900, "a_hz": 1.0, "b_hz": 2.0},
    )


# Causes.


@pytest.mark.parametrize(
    ("covariance", "sound"),
    [
        ([[1.0, 0.5], [0.5, 1.0]], True),
        ([[1.0, 2.0], [2.0, 1.0]], False),
        ([[1.0, 0.5], [0.4, 1.0]], False),
        ([[-1.0, 0.0], [0.0, -1.0]], False),
        ([[1.0, np.nan], [np.nan, 1.0]], False),
    ],
)
def test_invariants_catch_a_broken_covariance(
    covariance: Any,
    sound: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = SimpleNamespace(
        _x=np.zeros(2),
        _P=np.array(covariance),
        update=lambda *_: SimpleNamespace(frequency_hz=60.0, valid=True),
    )
    monkeypatch.setattr(study.EstimatorRegistry, "build", lambda *_: fake)
    assert study.track("UKF", (1.0, 0.01), np.zeros(3)).sound is sound


def test_cause_follows_the_registered_order() -> None:
    good, bad = study.Output(*flat(), True), study.Output(*flat(20.0), True)
    broken = bad._replace(sound=False)

    def cause(none: Any, state: Any, precise: bool | None) -> str:
        return study.cause({"none": none, "true_state": state}, TRUTH, precise)

    assert cause(bad, good, False) == cause(bad, good, None) == "initialization"
    assert cause(bad, bad, False) == "tracking"
    assert cause(bad, good, True) == cause(broken, good, False) == "numerical"


# Statistics.


@pytest.mark.parametrize(
    ("count", "total"),
    [(0, 60), (57, 60), (720, 720), (700, 720)],
)
def test_wilson_matches_scipy(count: int, total: int) -> None:
    expected = binomtest(count, total).proportion_ci(method="wilson")
    assert study.wilson(count, total) == pytest.approx(tuple(expected), abs=1e-12)


def test_paired_proportions_matches_the_published_formula() -> None:
    diff, low, high = study.paired_proportions(3, 20, 100)
    # (4 - 21)/102 and the adjusted variance, computed by hand.
    centre = -17 / 102
    half = 1.959964 * math.sqrt((25 / 102 - centre**2) / 102)
    assert (diff, low, high) == pytest.approx(
        (-0.17, centre - half, centre + half),
        abs=1e-6,
    )
    assert (
        study.paired_proportions(0, 0, 720)[1]
        < 0
        < study.paired_proportions(0, 0, 720)[2]
    )


def test_paired_mean_keeps_strata_and_withholds() -> None:
    values = {0: [1.0] * 60, 1: [3.0] * 60}
    out = study.paired_mean(values, 120)
    # Constant inside each stratum: stratified draws have no spread.
    assert (out["mean"], out["low"], out["high"]) == pytest.approx((2.0, 2.0, 2.0))
    assert out["maximum"] == 3.0
    assert study.paired_mean(values, 126)["mean"] is not None
    assert study.paired_mean(values, 127)["mean"] is None


def test_missing_usable_results_enter_the_overall_median() -> None:
    row = {
        "captured": "0",
        "rmse_hz": "",
        "usable_wide_ms": "",
        "lost_after": "0",
        "abstention_ms": "0",
        "wrong_valid_ms": "0",
        "sound": "1",
    }
    cell = study.cell_summary([{**row, "usable_ms": x} for x in ("40", "50", "")])
    assert (cell["usable_ms_median"], cell["usable_median_all_ms"]) == (45, 50)
    cell = study.cell_summary([{**row, "usable_ms": x} for x in ("40", "", "")])
    assert (cell["usable_never"], cell["usable_median_all_ms"]) == (2, None)


def test_hypotheses_use_the_registered_cells_and_directions() -> None:
    """An interval above zero supports H2 only. The clean cells must be ignored."""
    compared = [
        {
            "nominal": str(nominal),
            "noise": noise,
            "method": method,
            "a": "/".join(a),
            "b": "/".join(b),
            **{
                f"{metric}_{name}": value * (1 if noise == "snr40" else -1)
                for metric in ("capture", "rmse", "usable")
                for name, value in (
                    ("difference", 2),
                    ("mean", 2),
                    ("low", 1),
                    ("high", 3),
                )
            },
        }
        for nominal in study.NOMINALS
        for noise in study.NOISES
        for method, a, b in study.contrasts()
    ]
    rows = study.hypotheses(compared, [{"sound": "1"}, {"sound": "0"}])
    assert [r["hypothesis"] for r in rows] == [
        "H1",
        *["H2"] * 2,
        *["H3"] * 12,
        *["H4"] * 2,
        "H5",
    ]
    assert {r["result"] for r in rows if r["hypothesis"] == "H2"} == {"supported"}
    assert {r["result"] for r in rows if r["hypothesis"] != "H2"} == {"contradicted"}
    assert (rows[0]["nominal"], rows[0]["a"], rows[0]["b"]) == (
        "60",
        "tuned_rms/matched",
        "rms/matched",
    )
    for row in compared:
        row.update(capture_low=-1, rmse_low=None)
    rows = study.hypotheses(compared, [{"sound": "1"}])
    assert [r["result"] for r in rows[:4]] == ["not demonstrated"] * 3 + ["withheld"]
    assert rows[-1]["result"] == "supported"


def test_reduction_pairs_blocks_and_applies_the_shared_support(tmp_path: Path) -> None:
    """One development block. A pair with too few shared samples is dropped."""
    inputs = [
        (study.DEVELOPMENT, 0, 0, nominal, noise)
        for nominal in study.NOMINALS
        for noise in study.NOISES
    ]
    base = {"captured": 1, "rmse_hz": 1.0, "usable_ms": 40.0, "usable_wide_ms": 40.0}
    base |= {"lost_after": 0, "abstention_ms": 0.0, "wrong_valid_ms": 0.0, "sound": 1}
    trials, partial = [], []
    for _, stratum, block, nominal, noise in inputs:
        key = {"nominal": nominal, "noise": noise, "stratum": stratum, "block": block}
        for method in study.METHODS:
            for arm in study.ARMS:
                for start in study.STARTS:
                    name = {**key, "method": method, "arm": arm, "start": start}
                    lost = (arm, start) == ("tuned_rms", "off")
                    trials.append({**name, **base, "captured": int(not lost)})
            pair = {"a": "tuned_rms/matched", "b": "tuned_rms/off"}
            shared = 2_849 if method == "UKF" else 2_850
            partial.append(
                {
                    **key,
                    "method": method,
                    **pair,
                    "shared": shared,
                    "a_hz": 1.0,
                    "b_hz": 4.0,
                },
            )
    study.write_csv(tmp_path / "trials.csv.gz", trials)
    study.write_csv(tmp_path / "partial.csv.gz", partial)
    tables = study.reduce(tmp_path)
    found = {
        r["method"]: r
        for r in tables["contrasts.csv"]
        if (r["nominal"], r["noise"], r["a"]) == ("60", "clean", "tuned_rms/matched")
        and r["b"] == "tuned_rms/off"
    }
    assert (found["UKF"]["only_a"], found["UKF"]["only_b"]) == (1, 0)
    assert found["UKF"]["capture_difference"] == 1
    assert (found["UKF"]["rmse_pairs"], found["UKF"]["rmse_mean"]) == (0, None)
    assert (found["CKF"]["rmse_pairs"], found["CKF"]["rmse_mean"]) == (1, -3.0)


# Stored evidence.


def test_stored_tables_follow_from_the_stored_trials() -> None:
    manifest = study.json.loads(
        (study.EVIDENCE / "manifest.json").read_text(encoding="utf8"),
    )
    assert manifest["protocol_sha256"] == study.LOCK
    assert (manifest["split"], manifest["blocks_per_stratum"]) == (
        study.CONFIRMATION,
        60,
    )
    assert manifest["trials"] == 12 * 60 * 2 * 2 * 2 * 3 * 4
    for name, rows in study.reduce(study.EVIDENCE).items():
        assert (
            study.differences(study.read_csv(study.EVIDENCE / name), rows, 1e-6) == []
        )


def test_stored_causes_cover_every_loss() -> None:
    known = study.read_csv(study.EVIDENCE / "known.csv")
    archived = [r["sha256"] for r in study.known_rows()]
    assert [r["sha256"] for r in known] == archived
    assert {r["cause"] for r in known} == {"initialization"}
    pool = study.read_csv(study.EVIDENCE / "pool.csv")
    lost = sum(
        int(r["trials"]) - int(r["captured"])
        for r in pool
        if (r["method"], r["arm"]) == ("UKF", "tuned_rms")
    )
    assert len(study.read_csv(study.EVIDENCE / "diagnosis.csv")) == lost == 263


def test_difference_report_sees_a_changed_number() -> None:
    row = {"a": "1", "b": ""}
    assert study.differences([row], [{"a": 1.0, "b": None}], 1e-6) == []
    assert study.differences([row], [{"a": 1.01, "b": None}], 1e-6)
    assert study.differences([row], [{"a": 1, "b": 2}], 1e-6)
    assert study.differences([row], [], 1e-6)


def test_changed_input_bytes_are_reported_as_a_warning(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = study.signal
    monkeypatch.setattr(study, "signal", lambda *a: np.nextafter(original(*a), 9))
    names = [x for x in study.input_warnings() if x.startswith("input of")]
    assert names == [
        "input of stratum 0, block 0, 60 Hz",
        "input of stratum 7, block 0, 50 Hz",
    ]


# Post-hoc sweeps, requested by the review. Not registered.


@pytest.mark.parametrize("floor", [20.0, 24.0])
def test_batched_copy_follows_the_shipped_filter(
    floor: float,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Also with another lower limit, set here on the class for this test only."""
    shipped = type(EstimatorRegistry.build("UKF", {}))
    monkeypatch.setattr(shipped, "MIN_VALID_FREQ_HZ", 2 * floor)
    draws = [study.draw(study.CONFIRMATION, 9, b) for b in (1, 2)]
    v = np.array([study.signal(d, 60, "snr40") for d in draws]).T
    peak = posthoc.rms_peak(v, 167)
    batch = posthoc.batch_ukf(v, peak, 60.0, floor_hz=floor)
    for i in range(2):
        single = study.track("UKF", (0.25, 0.01), v[:, i], peak[:, i], 60.0)
        assert np.abs(batch[:, i] - single.hz).max() < 1e-3
    assert posthoc.captured(batch, TRUTH).tolist() == [floor == 24.0, True]


def test_lower_limit_decides_the_losses_at_both_nominals() -> None:
    """Repeats four rows of the post-hoc table. It is not evidence for a new limit."""
    r = posthoc.records()
    table = {
        (x["post_hoc_nominal"], x["post_hoc_start_hz"], x["post_hoc_floor_hz"]): x
        for x in study.read_csv(study.EVIDENCE / "posthoc-floor.csv")
    }
    lost = []
    for nominal, floor in ((60, 20.0), (60, 24.0), (50, 20.0), (50, 50 / 3)):
        row = posthoc.describe(r, nominal, float(nominal), floor_hz=floor)
        stored = table[str(nominal), str(nominal), str(study.fmt(floor))]
        assert row["post_hoc_lost"] == int(stored["post_hoc_lost"])
        lost.append(row["post_hoc_lost"])
    assert lost == [35, 0, 0, 79]


def test_every_post_hoc_column_is_labelled() -> None:
    for name in posthoc.SWEEPS:
        for column in study.read_csv(study.EVIDENCE / name)[0]:
            assert column.startswith("post_hoc_")
