"""Validity policies of IpDFT, FFTPeak, RDFT and WLS (#304)."""

from __future__ import annotations

import csv
from itertools import product
from pathlib import Path
import shutil
import subprocess
from typing import Any

import numpy as np
import pytest
from scripts import validity304 as study

from openfreqbench.estimators.registry import EstimatorRegistry

EVIDENCE = Path(__file__).parents[1] / "docs/next/evidencia"
STRICT = {"validity_policy": "in-band-v1"}
METHODS = tuple(study.CORRECTIONS)
COMBINATIONS = [
    (method, option)
    for method, correction in study.CORRECTIONS.items()
    for option in ({}, correction)
]


def run(
    method: str,
    voltage: np.ndarray[Any, Any],
    **config: Any,
) -> study.Trace:
    estimator = EstimatorRegistry.build(method, config={"fs": study.FS, **config})
    return study.stream(estimator, voltage)


# Characterization of the four legacy defects. These tests freeze the published
# masks and do NOT state that they are correct.


def test_legacy_characterization_fft_peak_substitutes_nominal_as_valid() -> None:
    config = {"window_size": 256}
    hz, valid = run("FFTPeak", study.tone(50.0), **config)
    assert valid[255:].all()
    assert set(hz[255:]) == {60.0}
    strict_hz, strict = run("FFTPeak", study.tone(50.0), **config, **STRICT)
    assert not strict.any()
    np.testing.assert_array_equal(strict_hz, hz)


@pytest.mark.parametrize("option", [{}, study.CORRECTIONS["IpDFT"]])
@pytest.mark.parametrize(
    ("voltage", "delivered"),
    [(study.absent("silence"), 5 * study.FS / 1024), (study.tone(100.0), 60.0)],
)
def test_legacy_characterization_ipdft_reads_silence_and_100_hz_as_valid(
    voltage: np.ndarray[Any, Any],
    delivered: float,
    option: dict[str, Any],
) -> None:
    hz, valid = run("IpDFT", voltage, **option)
    assert valid[1023:].all()
    assert set(hz[1023:]) == {delivered}
    strict_hz, strict = run("IpDFT", voltage, **option, **STRICT)
    assert not strict.any()
    np.testing.assert_array_equal(strict_hz, hz)


def test_legacy_characterization_rdft_holds_out_of_band_samples_as_valid() -> None:
    config = {"nominal_hz": 50.0}
    hz, valid = run("RDFT", study.tone(50.0), **config)
    _, strict = run("RDFT", study.tone(50.0), **config, **STRICT)
    scored = slice(study.SETTLE, None)
    assert valid[scored].all()
    assert np.mean(~strict[scored]) == pytest.approx(0.16, abs=1e-3)
    # Every withdrawn sample repeats the previous output.
    withdrawn = np.flatnonzero(valid & ~strict)
    withdrawn = withdrawn[withdrawn >= study.SETTLE]
    np.testing.assert_array_equal(hz[withdrawn], hz[withdrawn - 1])


def test_legacy_characterization_wls_marks_initial_nominal_as_valid() -> None:
    config = {"window_size": 128, "hop_size": 256}
    hz, valid = run("WLS", study.tone(50.0)[:600], **config)
    assert np.flatnonzero(valid)[0] == 127
    assert set(hz[127:255]) == {60.0}
    assert hz[255] != 60.0
    _, strict = run("WLS", study.tone(50.0)[:600], **config, **STRICT)
    assert np.flatnonzero(strict)[0] == 255


# Contract of the opt-in policy.


@pytest.mark.parametrize(("method", "option"), COMBINATIONS)
def test_policy_only_withdraws_samples_and_never_changes_the_frequency(
    method: str,
    option: dict[str, Any],
) -> None:
    corrupted = study.tone(60.0)
    corrupted[7_000] = np.nan
    interrupted = study.tone(60.0)
    interrupted[slice(*study.GAP)] = 0.0
    cases = (study.absent("noise only"), interrupted, study.tone(41.0), corrupted)
    for voltage in cases:
        legacy_hz, legacy = run(method, voltage, **option)
        hz, strict = run(method, voltage, **option, **STRICT)
        assert hz.tobytes() == legacy_hz.tobytes()
        assert not np.any(strict & ~legacy)
        assert np.isfinite(hz).all()


@pytest.mark.parametrize(("method", "option"), COMBINATIONS)
def test_clean_nominal_tone_keeps_its_coverage(
    method: str,
    option: dict[str, Any],
) -> None:
    """Positive control for every combination with the bias corrections."""
    _, legacy = run(method, study.tone(60.0), **option)
    _, strict = run(method, study.tone(60.0), **option, **STRICT)
    assert strict[study.SETTLE :].all()
    np.testing.assert_array_equal(strict, legacy)


@pytest.mark.parametrize(("method", "option"), COMBINATIONS)
@pytest.mark.parametrize("scale", [1e-6, 1.0, 1e5])
def test_constant_windows_are_rejected_from_1e_minus_6_to_1e5(
    method: str,
    option: dict[str, Any],
    scale: float,
) -> None:
    for level in (0.0, 1.0):
        voltage = scale * study.tone(60.0)
        voltage[slice(*study.GAP)] = scale * level
        _, strict = run(method, voltage, **option, **STRICT)
        # One window and one hop at most to replace the last mixed frame.
        assert not strict[study.GAP[0] + 1_600 : study.GAP[1]].any()
        assert strict[study.GAP[1] + 1_600 :].all()


def test_rdft_residue_after_a_large_signal_stays_valid_in_legacy() -> None:
    """Characterization: rounding residue rotates at the in-band bin frequency."""
    voltage = 1e5 * study.tone(60.0)
    voltage[slice(*study.GAP)] = 0.0
    silent = slice(study.GAP[0] + 300, study.GAP[1])
    assert run("RDFT", voltage)[1][silent].all()
    assert not run("RDFT", voltage, **STRICT)[1][silent].any()


@pytest.mark.parametrize("method", ["IpDFT", "FFTPeak"])
@pytest.mark.parametrize("corrected", [False, True])
def test_default_window_rejects_the_tabulated_tones_outside_the_band(
    method: str,
    corrected: bool,
) -> None:
    """The nearest tones are 1 Hz below and 5 Hz above the band."""
    option = study.CORRECTIONS[method] if corrected else {}
    for hz in study.OUTSIDE_HZ:
        assert not run(method, study.tone(hz)[:6_000], **option, **STRICT)[1].any()


def test_hann_curvature_changes_sign_one_bin_from_the_tone() -> None:
    """Derivation of the peak criterion for the large-N Hann main lobe."""
    n = 4096
    window = np.hanning(n + 1)[:-1]
    for d in (-1.4, -1.05, -0.95, -0.4, 0.0, 0.6, 0.95, 1.05, 1.4):
        frame = window * np.exp(2j * np.pi * (500 + d) * np.arange(n) / n)
        left, peak, right = np.abs(np.fft.fft(frame))[499:502]
        curvature = (left - 2 * peak + right) / peak
        assert (curvature < 0) == (abs(d) < 1)
        if abs(d) < 1:
            expected = 4 * (d * d - 1) / (4 - d * d)
            assert curvature == pytest.approx(expected, abs=1e-4)


def test_failure_case_wls_accepts_a_side_lobe_of_an_outside_tone() -> None:
    """Known limit: the maximum is interior, so in-band-v1 keeps it."""
    for option in ({}, study.CORRECTIONS["WLS"]):
        hz, strict = run("WLS", study.tone(100.0), **option, **STRICT)
        assert strict[study.SETTLE :].all()
        assert np.all((hz[study.SETTLE :] > 70) & (hz[study.SETTLE :] < 74))


@pytest.mark.parametrize(
    ("method", "window", "hz", "coverage", "error"),
    [
        ("IpDFT", 1024, 39.5, 1.0, 2.9),
        ("IpDFT", 256, 39.0, 0.5, 13.0),
        ("IpDFT", 128, 81.0, 0.5, 40.0),
        ("FFTPeak", 512, 80.5, 1.0, 0.5),
        ("FFTPeak", 128, 20.0, 0.05, 55.0),
        ("FFTPeak", 128, 85.0, 0.5, 30.0),
    ],
)
def test_failure_case_spectral_methods_accept_near_or_short_window_tones(
    method: str,
    window: int,
    hz: float,
    coverage: float,
    error: float,
) -> None:
    """Known limit: one bin is 78 Hz wide with 128 samples at 10 kHz."""
    row = study.outside_row(method, {"window_size": window}, hz)
    assert row["coverage_in_band"] >= coverage
    assert row["max_abs_error_in_band_hz"] > error


@pytest.mark.parametrize("option", [{}, study.CORRECTIONS["WLS"]])
@pytest.mark.parametrize(
    "kind",
    [
        "constant with 1 ULP steps",
        "constant with 1e-4 steps",
        "decaying constant",
        "ramp",
    ],
)
def test_failure_case_wls_accepts_offsets_without_a_tone(
    kind: str,
    option: dict[str, Any],
) -> None:
    """Known limit: no test of how much of the window the sinusoid explains."""
    hz, strict = run("WLS", study.absent(kind), **option, **STRICT)
    assert strict[study.SETTLE :].all()
    assert np.all((hz[study.SETTLE :] > 47) & (hz[study.SETTLE :] < 49))


@pytest.mark.parametrize("option", [{}, study.CORRECTIONS["WLS"]])
def test_wls_rejects_a_flat_criterion(option: dict[str, Any]) -> None:
    single = np.zeros(4_000)
    single[1_000] = 1e-300
    for voltage in (single, study.absent("1e-300 alternation")[:4_000]):
        assert run("WLS", voltage, **option)[1][511:].all()
        assert not run("WLS", voltage, **option, **STRICT)[1].any()


def test_failure_case_noise_without_a_tone_is_often_valid() -> None:
    for method in METHODS:
        _, strict = run(method, study.absent("noise only"), **STRICT)
        assert 0.3 < np.mean(strict[study.SETTLE :]) < 0.8


def test_non_finite_input_never_becomes_valid_until_it_leaves_the_state() -> None:
    voltage = study.tone(60.0)[:8_000]
    voltage[3_000] = np.nan
    for method, window in (("IpDFT", 1024), ("WLS", 512), ("FFTPeak", 512)):
        _, strict = run(method, voltage, **STRICT)
        held = window // 2  # the last clean frame is held for one hop at most
        assert not strict[3_000 + held : 3_000 + window].any()
        assert strict[3_000 + 2 * window :].all()
    # The recursive phasor never recovers without reset(), as in legacy-v1.
    for policy in study.POLICIES:
        assert not run("RDFT", voltage, validity_policy=policy)[1][3_000:].any()


@pytest.mark.parametrize(("method", "option"), COMBINATIONS)
def test_reset_restores_the_initial_mask(method: str, option: dict[str, Any]) -> None:
    config = {"fs": study.FS, **option, **STRICT}
    for before in ("silence", "constant", "noise only"):
        used = EstimatorRegistry.build(method, config=config)
        study.stream(used, study.absent(before)[:3_333])
        used.reset()
        fresh = EstimatorRegistry.build(method, config=config)
        for voltage in (study.tone(60.0)[:3_000], np.ones(3_000)):
            for actual, expected in zip(
                study.stream(used, voltage),
                study.stream(fresh, voltage),
                strict=True,
            ):
                np.testing.assert_array_equal(actual, expected)
            used.reset()
            fresh.reset()


def test_policy_is_opt_in_and_rejects_unknown_names() -> None:
    for method in METHODS:
        cls = EstimatorRegistry.get(method)
        assert "validity_policy" not in cls.default_config()
        assert "validity_policy" not in [p.name for p in cls.tuning_spec().params]
        with pytest.raises(ValueError, match=f"Unknown {method} validity_policy"):
            cls(config={"validity_policy": "measured-v1"})


@pytest.mark.parametrize(("method", "option"), COMBINATIONS)
def test_omitting_the_policy_equals_legacy(
    method: str,
    option: dict[str, Any],
) -> None:
    voltage = study.absent("noise only")
    omitted = run(method, voltage, **option)
    explicit = run(method, voltage, **option, validity_policy="legacy-v1")
    for actual, expected in zip(omitted, explicit, strict=True):
        assert actual.tobytes() == expected.tobytes()


def test_defaults_are_bitwise_identical_to_the_previous_revision() -> None:
    """Sample of the full check that the measurements job runs in CI."""
    if not shutil.which("git") or not (study.ROOT / ".git").exists():
        pytest.skip("The full-history measurements job runs the identity check")
    known = subprocess.run(
        ["git", "cat-file", "-e", f"{study.BASELINE}^{{commit}}"],
        cwd=study.ROOT,
        capture_output=True,
        check=False,
    )
    if known.returncode:
        pytest.skip("The baseline revision is not in this checkout")
    assert study.identity(study.BASELINE, every=7) == 26


# Evidence tables.


def rows(name: str) -> list[dict[str, str]]:
    with (EVIDENCE / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


@pytest.mark.parametrize(
    ("name", "every"),
    [
        ("validez-304.csv", 17),
        ("validez-304-bordes.csv", 13),
        ("validez-304-exterior.csv", 13),
        ("validez-304-cortes.csv", 7),
        ("validez-304-pares.csv", 3),
    ],
)
def test_committed_tables_match_the_code(name: str, every: int) -> None:
    """Sample of the rows. ``--check`` covers all of them in CI."""
    assert study.differences(name, EVIDENCE, every) == []


def test_ipdft_records_keep_the_published_scores_under_both_policies() -> None:
    """Compare with the table published in #291 without running the records."""
    published = rows("ipdft291.csv")
    names = {"default": "legacy-v1", "interpolation_policy=hann-v1": "hann-v1"}
    table = {
        (r["fixture"], float(r["nominal_hz"]), names[r["options"]]): r
        for r in rows("validez-304-ipdft291.csv")
    }
    assert len(table) == len(published) == 24
    for row in published:
        new = table[row["case"], float(row["nominal_hz"]), row["policy"]]
        for policy, support in product(("legacy", "in_band"), ("coverage", "rmse")):
            column = f"{support}_{policy}" + ("_hz" if support == "rmse" else "")
            old = row["coverage" if support == "coverage" else "rmse_hz"]
            assert float(new[column]) == pytest.approx(float(old), abs=6e-5)


def test_substituted_frames_reverse_a_comparison() -> None:
    """The parabola wins at 60 Hz only because its fallback equals the truth."""
    legacy, strict = (
        row
        for row in (job() for job in study.pairs())
        if row["nominal_hz"] == 60.0 and row["first"].startswith("FFTPeak")
    )
    assert legacy["rmse_first_hz"] < legacy["rmse_second_hz"]
    assert strict["rmse_first_hz"] > strict["rmse_second_hz"]
    # Too little shared support for a conclusion under the rule of #209.
    assert strict["comparison"] == "withheld"
