"""Policy "explained-refill-v2" of IpDFT, FFTPeak, RDFT and WLS (#312)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest
from scripts import energy312 as study
from scripts.validity304 import absent, stream

from openfreqbench.estimators.common import validity

CONFIGURATIONS = study.CONFIGURATIONS
TONE = study.tone(60.0, 6_000, 0.3)


def run(method: str, option: study.Row, voltage: Any, policy: str = study.NEW) -> Any:
    return stream(study.build(method, option, policy), voltage)


def first_valid(method: str, option: study.Row) -> int:
    """Index of the first valid sample of a clean tone that starts at 0."""
    return int(np.argmax(run(method, option, TONE)[1]))


# Explained-energy ratio.


def test_threshold_is_the_registered_selection() -> None:
    assert validity.MIN_EXPLAINED_RATIO == 0.2


@pytest.mark.parametrize("scale", [1e-300, 1e-6, 1.0, 1e5, 1e300])
def test_ratio_is_one_for_the_exact_tone_at_any_scale(scale: float) -> None:
    for window in (None, np.hanning(512)):
        ratio = validity.explained_ratio(scale * TONE[:512], 60.0, study.FS, window)
        assert ratio == pytest.approx(1.0, abs=1e-9)


def test_ratio_counts_an_offset_as_unexplained_energy() -> None:
    """Over whole cycles: tone energy 1/2 against offset energy d**2."""
    whole = study.tone(50.0, 1_000, 0.3)
    for offset in (0.1, 1.0, 2.0):
        ratio = validity.explained_ratio(whole + offset, 50.0, study.FS)
        assert ratio == pytest.approx(0.5 / (0.5 + offset**2), abs=1e-9)


def test_ratio_matches_a_generic_least_squares_solver() -> None:
    rng = np.random.default_rng(5)
    y, w = rng.normal(size=200), np.hanning(200)
    phase = 2 * np.pi * 47.0 * np.arange(200) / study.FS
    basis = np.column_stack([np.cos(phase), np.sin(phase)]) * w[:, None]
    fit = basis @ np.linalg.lstsq(basis, y * w, rcond=None)[0]
    expected = float(fit @ fit / np.sum((y * w) ** 2))
    assert validity.explained_ratio(y, 47.0, study.FS, w) == pytest.approx(expected)


@pytest.mark.parametrize("value", [0.0, np.nan, np.inf])
def test_ratio_is_zero_without_finite_energy(value: float) -> None:
    samples = np.ones(64) * (value == value)
    samples[5] = value
    if value == 0.0:
        samples[:] = 0.0
    assert validity.explained_ratio(samples, 60.0, study.FS) == 0.0


@pytest.mark.parametrize(("method", "option"), CONFIGURATIONS)
def test_threshold_decides_the_mask(
    method: str,
    option: study.Row,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The estimator compares the ratio of its own window with the constant."""
    for ratio, expected in ((0.2, True), (np.nextafter(0.2, 0.0), False)):
        monkeypatch.setattr(validity, "explained_ratio", lambda *a, r=ratio: r)
        assert run(method, option, TONE)[1].any() == expected


# Refill.


def test_refill_counts_exactly_the_support() -> None:
    state = validity.FrameSupport(window=5, support=8)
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


def test_run_ignores_the_policy() -> None:
    """Known limit: batch runners receive frequencies without a mask."""
    noise = absent("noise only")[:3_000]
    for method, option in CONFIGURATIONS:
        new, old = (study.build(method, option, p) for p in (study.NEW, "legacy-v1"))
        assert new.run(noise).tobytes() == old.run(noise).tobytes()
