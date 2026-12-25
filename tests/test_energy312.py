"""Study of the "explained-refill-v2" rule (#312), which failed its confirmation.

The package does not offer the rule. These tests cover its only implementation,
in scripts/energy312.py, and the stored evidence.
"""

from __future__ import annotations

import csv
import hashlib
from itertools import product
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from scripts import energy312 as study
from scripts.validity304 import absent, stream

from openfreqbench.estimators.registry import EstimatorRegistry

EVIDENCE = Path(__file__).parents[1] / "docs/next/evidencia"
CONFIGURATIONS = study.CONFIGURATIONS
TONE = study.tone(60.0, 6_000, 0.3)


def run(method: str, option: study.Row, voltage: Any, policy: str = study.NEW) -> Any:
    return stream(study.build(method, option, policy), voltage)


# Explained-energy ratio.


def test_threshold_is_the_registered_selection() -> None:
    assert study.MIN_EXPLAINED_RATIO == 0.2


@pytest.mark.parametrize("scale", [1e-300, 1e-6, 1.0, 1e5, 1e300])
def test_ratio_is_one_for_the_exact_tone_at_any_scale(scale: float) -> None:
    for window in (None, np.hanning(512)):
        ratio = study.explained_ratio(scale * TONE[:512], 60.0, study.FS, window)
        assert ratio == pytest.approx(1.0, abs=1e-9)


def test_ratio_counts_an_offset_as_unexplained_energy() -> None:
    """Over whole cycles: tone energy 1/2 against offset energy d**2."""
    whole = study.tone(50.0, 1_000, 0.3)
    for offset in (0.1, 1.0, 2.0):
        ratio = study.explained_ratio(whole + offset, 50.0, study.FS)
        assert ratio == pytest.approx(0.5 / (0.5 + offset**2), abs=1e-9)


def test_ratio_matches_a_generic_least_squares_solver() -> None:
    rng = np.random.default_rng(5)
    y, w = rng.normal(size=200), np.hanning(200)
    phase = 2 * np.pi * 47.0 * np.arange(200) / study.FS
    basis = np.column_stack([np.cos(phase), np.sin(phase)]) * w[:, None]
    fit = basis @ np.linalg.lstsq(basis, y * w, rcond=None)[0]
    expected = float(fit @ fit / np.sum((y * w) ** 2))
    assert study.explained_ratio(y, 47.0, study.FS, w) == pytest.approx(expected)


@pytest.mark.parametrize("value", [0.0, np.nan, np.inf])
def test_ratio_is_zero_without_finite_energy(value: float) -> None:
    samples = np.ones(64) * (value == value)
    samples[5] = value
    if value == 0.0:
        samples[:] = 0.0
    assert study.explained_ratio(samples, 60.0, study.FS) == 0.0


@pytest.mark.parametrize(("method", "option"), CONFIGURATIONS)
def test_threshold_decides_the_mask(
    method: str,
    option: study.Row,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The estimator compares the ratio of its own window with the constant."""
    for ratio, expected in ((0.2, True), (np.nextafter(0.2, 0.0), False)):
        monkeypatch.setattr(study, "explained_ratio", lambda *a, r=ratio: r)
        assert run(method, option, TONE)[1].any() == expected


# Refill.


def test_refill_counts_exactly_the_support() -> None:
    state = study.Refill(window=5, support=8)
    ramp = [float(i) for i in range(1, 30)]
    assert [state.push(v) for v in ramp[:9]] == [False] * 7 + [True] * 2
    assert not state.push(np.inf)
    assert [state.push(v) for v in ramp[:8]] == [False] * 7 + [True]
    # Four equal samples do not empty the support. The fifth one does.
    assert [state.push(100.0) for _ in range(5)] == [True] * 4 + [False]
    assert [state.push(v) for v in ramp[:8]] == [False] * 7 + [True]


@pytest.mark.parametrize(("method", "option"), CONFIGURATIONS)
@pytest.mark.parametrize("bad", [np.nan, np.inf, -np.inf])
def test_non_finite_sample_withdraws_validity_for_a_full_support(
    method: str,
    option: study.Row,
    bad: float,
) -> None:
    support = study.support_length(method, option)
    voltage = TONE.copy()
    voltage[2_600] = bad
    hz, valid = run(method, option, voltage)
    assert np.isfinite(hz).all()
    assert valid[2_599]
    assert not valid[2_600 : 2_600 + support].any()
    if method == "RDFT":
        # Known limit, as in legacy-v1: the phasor stays non-finite until reset().
        assert not valid[2_600:].any()
    else:
        # The next complete frame arrives within one hop.
        assert valid[2_600 + support + support // 2 :].all()


def test_stale_estimate_does_not_return_when_the_hop_exceeds_the_window() -> None:
    """The count refills before the next search, so the old value must stay out."""
    option = {"window_size": 256, "hop_size": 1_024}
    voltage = TONE.copy()
    voltage[2_100] = np.nan
    _, valid = run("WLS", option, voltage)
    assert valid[2_099]
    assert not valid[2_100:3_071].any()
    assert valid[3_071:].all()


@pytest.mark.parametrize(("method", "option"), CONFIGURATIONS)
def test_zero_gap_returns_only_uncontaminated_estimates(
    method: str,
    option: study.Row,
) -> None:
    support = study.support_length(method, option)
    voltage = TONE.copy()
    voltage[2_300:3_700] = 0.0
    hz, valid = run(method, option, voltage)
    expected, _ = run(method, option, TONE)
    assert not valid[3_700 : 3_700 + support - 1].any()
    after = 3_700 + np.flatnonzero(valid[3_700:])
    assert after.size
    np.testing.assert_allclose(hz[after], expected[after], atol=1e-6)
    # Positive control: in-band-v1 returns earlier and with wrong values.
    old_hz, old = run(method, option, voltage, study.OLD)
    early = 3_700 + np.flatnonzero(old[3_700 : 3_700 + support - 1])
    assert np.max(np.abs(old_hz - expected)[early]) > 0.1


# Contract.


@pytest.mark.parametrize(("method", "option"), CONFIGURATIONS)
@pytest.mark.parametrize("scale", [1e-6, 1.0, 1e5])
def test_clean_tone_stays_valid(method: str, option: study.Row, scale: float) -> None:
    _, valid = run(method, option, scale * TONE)
    start = int(np.argmax(valid))
    assert start < 1_100
    assert valid[start:].all()


@pytest.mark.parametrize(("method", "option"), CONFIGURATIONS)
def test_policy_only_withdraws_and_never_changes_the_frequency(
    method: str,
    option: study.Row,
) -> None:
    rng = np.random.default_rng(1)
    broken = TONE.copy()
    broken[2_500] = np.nan
    cases = (rng.normal(size=5_000), broken, study.tone(47.0, 5_000, 1.0))
    for voltage in cases:
        old_hz, old = run(method, option, voltage, study.OLD)
        hz, new = run(method, option, voltage)
        assert hz.tobytes() == old_hz.tobytes()
        assert not np.any(new & ~old)


@pytest.mark.parametrize(("method", "option"), CONFIGURATIONS)
def test_mask_does_not_depend_on_future_samples(
    method: str,
    option: study.Row,
) -> None:
    voltage = TONE[:4_000] + 0.3 * np.random.default_rng(2).normal(size=4_000)
    changed = voltage.copy()
    changed[3_000:] = np.nan
    for a, b in zip(
        run(method, option, voltage),
        run(method, option, changed),
        strict=True,
    ):
        assert a[:3_000].tobytes() == b[:3_000].tobytes()


@pytest.mark.parametrize(("method", "option"), CONFIGURATIONS)
def test_reset_leaves_no_state(method: str, option: study.Row) -> None:
    fresh = stream(study.build(method, option, study.NEW), TONE[:3_000])
    for before in (np.zeros(700), TONE[:1_777], np.full(50, np.nan)):
        used = study.build(method, option, study.NEW)
        stream(used, before)
        used.reset()
        for a, b in zip(stream(used, TONE[:3_000]), fresh, strict=True):
            assert a.tobytes() == b.tobytes()


# Known misses of #304.


@pytest.mark.parametrize("option", [{}, study.CORRECTIONS["WLS"]])
def test_wls_now_rejects_inputs_without_a_tone(option: study.Row) -> None:
    kinds = (
        "constant with 1 ULP steps",
        "constant with 1e-4 steps",
        "decaying constant",
        "ramp",
    )
    cases = [absent(kind)[:6_000] for kind in kinds]
    cases += [study.tone(hz, 6_000, 0.3) for hz in (20.0, 100.0, 120.0, 300.0)]
    for voltage in cases:
        assert run("WLS", option, voltage, study.OLD)[1][2_000:].all()
        assert not run("WLS", option, voltage)[1].any()


def test_white_noise_is_rejected_with_the_default_windows() -> None:
    voltage = absent("noise only")[:8_000]
    for method, option in CONFIGURATIONS:
        assert run(method, option, voltage, study.OLD)[1].any()
        assert not run(method, option, voltage)[1].any()


# Decision and stored evidence.


def rows(name: str) -> list[dict[str, str]]:
    path = EVIDENCE / f"energia-312-{name}.csv"
    with path.open(encoding="utf-8", newline="") as stream_:
        return list(csv.DictReader(stream_))


def test_package_does_not_offer_the_rejected_policies() -> None:
    for method in study.CORRECTIONS:
        for policy in ("explained-refill-v1", "explained-refill-v2"):
            with pytest.raises(ValueError, match="validity_policy"):
                EstimatorRegistry.build(method, {"validity_policy": policy})


def test_batch_run_delivers_the_same_values_under_both_masks() -> None:
    """Known limit: runners that call run() receive no mask at all."""
    voltage = absent("noise only")[:3_000]
    for method, option in CONFIGURATIONS:
        strict = study.build(method, option, study.OLD).run(voltage)
        legacy = study.build(method, option, "legacy-v1").run(voltage)
        assert isinstance(strict, np.ndarray)
        assert strict.tobytes() == legacy.tobytes()


@pytest.mark.parametrize(
    ("name", "digest"),
    [
        (
            "energy312.json",
            "a94ae1e25a6cb63dd6a06348fb0097f553890ba45f79d77340cc563f365852d0",
        ),
        (
            "energy312-v2.json",
            "c99610f777eb041d57e59000e7c233e2577959023909e6ba3356f1b829ecb114",
        ),
    ],
)
def test_protocols_are_the_ones_pushed_before_the_results(
    name: str,
    digest: str,
) -> None:
    """SHA-256 at commits 0b7ca90 and 333b95e, with LF line endings."""
    path = study.ROOT / "docs/next/protocols" / name
    text = path.read_text(encoding="utf-8")
    assert hashlib.sha256(text.encode()).hexdigest() == digest


def test_stored_calibrations_give_the_reported_selections() -> None:
    assert study.select(rows("calibracion-v1"), first=True)[0] is None
    assert study.select(rows("calibracion"))[0] == study.MIN_EXPLAINED_RATIO


def test_stored_confirmation_fails_only_on_low_pass_noise() -> None:
    table = rows("confirmacion")
    missed = [r for r in table if r["passed"] == "False"]
    assert len(table) == 88
    assert len([r for r in table if r["role"] == "reject"]) == 64
    counts = {
        k: sum(r["class"] == k for r in missed) for k in ("ar1_noise", "random_walk")
    }
    assert counts == {"ar1_noise": 8, "random_walk": 7}
    assert len(missed) == 15
    assert all(r["passed"] == "True" for r in rows("huecos"))


def test_no_grid_threshold_meets_both_limits() -> None:
    """After the fact: another value of the same rule would not have passed."""
    table = rows("barrido-posterior")
    for threshold in study.GRID:
        failed = 0
        for method, option in CONFIGURATIONS:
            own = [
                r
                for r in table
                if (r["method"], r["options"]) == (method, study.describe(option))
            ]
            for r in own:
                if r["role"] == "reject":
                    failed += float(r[f"at_{threshold}"]) > study.MAX_REJECT
            for kind in {r["class"] for r in own if r["role"] == "keep"}:
                kept = [r for r in own if r["class"] == kind]
                base = sum(int(r["accurate_in_band"]) for r in kept)
                good = sum(
                    float(r[f"accurate_at_{threshold}"]) * int(r["accurate_in_band"])
                    for r in kept
                )
                failed += good / base < study.MIN_KEEP
        assert failed > 0, threshold


def test_sample_of_the_stored_tables_matches_the_code() -> None:
    """A few rows. ``check`` covers every table and is run by hand, not in CI."""
    for name, build, every in (
        ("fallos304", study.known_misses, 41),
        ("tonos", study.legitimate, 43),
        ("dinamica", study.dynamics, 47),
    ):
        stored, cases = rows(name), build()
        assert len(stored) == len(cases)
        for old, case in list(zip(stored, cases, strict=True))[::every]:
            assert study.same(old, study.formatted(study.compare(case)))
    assert study.same(
        rows("soporte314")[7],
        study.formatted(study.held_support(study.HELD[7])),
    )


def test_registered_limits() -> None:
    assert (study.MAX_REJECT, study.MIN_KEEP) == (0.01, 0.95)
    assert study.GAP_TOLERANCE_HZ == 1e-6
    for row in rows("confirmacion"):
        value = float(row["statistic"])
        reject = row["role"] == "reject"
        assert (row["passed"] == "True") == (value <= 0.01 if reject else value >= 0.95)


def test_original_coverage_criterion_would_have_failed_again() -> None:
    low = {
        (r["method"], r["options"], r["class"])
        for r in rows("confirmacion")
        if r["role"] == "keep" and float(r["retained"]) < study.MIN_KEEP
    }
    kinds = ("noisy_tone", "harmonics", "small_offset")
    assert low == {("RDFT", "default", kind) for kind in kinds}


def test_accurate_means_within_half_a_bin(monkeypatch: pytest.MonkeyPatch) -> None:
    """The registered widths, and errors on both sides of them."""
    expected = (4.8828, 4.8828, 9.7656, 9.7656, 19.5313, 10.0, 9.7656, 9.7656)
    for (method, option), width in zip(CONFIGURATIONS, expected, strict=True):
        assert study.half_bin_hz(method, option) == pytest.approx(width, abs=1e-4)
    n = 100
    error = np.where(np.arange(n) < 60, 4.88, 4.89)
    fake = study.Masks(60.0 + error, np.ones(n, bool), np.ones(n, bool), np.ones(n))
    monkeypatch.setattr(study, "masks", lambda *a: fake)
    record = ("keep", "noisy_tone", {"hz": 60.0, "snr_db": 40}, np.zeros(n))
    row = study._measure(("IpDFT", {}, record), first=0, sweep=False)
    assert row is not None
    assert (row["old"], row["accurate_old"], row["accurate_new"]) == (n, 60, 60)


def test_ar1_noise_has_the_registered_coefficient() -> None:
    noise = study.no_tone("ar1_noise", 500, np.random.default_rng(3))
    drive = np.random.default_rng(3).standard_normal(500)
    assert noise[0] == drive[0]
    np.testing.assert_allclose(noise[1:] - 0.95 * noise[:-1], drive[1:], atol=1e-12)
    # Share of the power between 40 and 80 Hz quoted in the note.
    hz = (np.arange(500_000) + 0.5) * study.FS / 2 / 500_000
    power = 1 / (1 - 1.9 * np.cos(2 * np.pi * hz / study.FS) + 0.95**2)
    share = power[(hz >= 40) & (hz <= 80)].sum() / power.sum()
    assert share == pytest.approx(0.204, abs=5e-4)


def test_gap_criterion_counts_every_sample_before_the_refill(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An estimator that is always valid fails on exactly L - 1 samples per gap."""

    def always_valid(estimator: Any, voltage: Any) -> Any:
        return np.full(len(voltage), 60.0), np.ones(len(voltage), dtype=bool)

    monkeypatch.setattr(study, "stream", always_valid)
    for configuration, support in ((("IpDFT", {}), 1_024), (("RDFT", {}), 264)):
        for row in study.gap_rows(configuration):
            assert row["valid_before_refill"] == 16 * (support - 1)
            assert row["passed"] is False


def test_post_hoc_trial_row_matches_the_code() -> None:
    stored = {
        (r["method"], r["options"], r["class"], r["mean_removed"]): r
        for r in rows("revision")
    }
    for remove_mean in (False, True):
        row = study.formatted(study.revision(("FFTPeak", {}, "offset 2", remove_mean)))
        key = (row["method"], row["options"], row["class"], row["mean_removed"])
        assert study.same(stored[key], row)


# Known misses that remain.


@pytest.mark.parametrize(("method", "option"), CONFIGURATIONS)
def test_failure_case_low_pass_noise_stays_valid(
    method: str,
    option: study.Row,
) -> None:
    """The class that made the confirmation fail, on another seed."""
    noise = study.no_tone("ar1_noise", 12_000, np.random.default_rng(77))
    assert np.mean(run(method, option, noise)[1][2_000:]) > study.MAX_REJECT


@pytest.mark.parametrize("method", ["IpDFT", "FFTPeak"])
def test_failure_case_short_windows_keep_outside_tones(method: str) -> None:
    """With 128 samples (about one cycle) the ratio withdraws nothing."""
    option = {"window_size": 128}
    for hz, phase in product((20.0, 85.0), (0.0, np.pi / 4)):
        voltage = study.tone(hz, 4_000, phase)
        _, old = run(method, option, voltage, study.OLD)
        _, new = run(method, option, voltage)
        assert old.any()
        np.testing.assert_array_equal(new[200:], old[200:])


def test_failure_case_rdft_keeps_wrong_readings_of_a_100_hz_tone() -> None:
    hz, valid = run("RDFT", {}, study.tone(100.0, 6_000, 0.0))
    assert valid.any()
    assert np.abs(hz - 100.0)[valid].min() > 20.0


def test_failure_case_short_gap_does_not_trigger_the_refill() -> None:
    """A gap shorter than the window leaves the error inside the valid samples."""
    voltage = TONE.copy()
    voltage[3_000:3_200] = 0.0
    hz, valid = run("WLS", study.CORRECTIONS["WLS"], voltage)
    assert valid[511:].all()
    assert np.abs(hz - 60.0)[511:].max() > 0.2


def test_cost_large_offset_withdraws_an_accurate_tone() -> None:
    option = study.CORRECTIONS["IpDFT"]
    hz, old = run("IpDFT", option, TONE + 2.0, study.OLD)
    assert old[1_023:].all()
    assert np.abs(hz - 60.0)[1_023:].max() < 0.1
    assert not run("IpDFT", option, TONE + 2.0)[1].any()
