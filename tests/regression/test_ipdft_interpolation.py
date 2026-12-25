"""Interpolation policies of the registered IpDFT (#291).

The legacy-v1 checks characterize a known bias that is kept for published
results. They do not describe correct behaviour.
"""

import csv
from pathlib import Path

import numpy as np
import pytest

from openfreqbench.estimators.registry import EstimatorRegistry

FS_HZ = 10_000.0
WINDOW = 1024
BIN_HZ = FS_HZ / WINDOW
# Largest hann-v1 error allowed on a clean tone at the default window. It covers
# the symmetric np.hanning window and the negative-frequency image.
CLEAN_TOLERANCE_HZ = 0.012


def _tone(frequency_hz, samples=4096, phase=0.0):
    time = np.arange(samples) / FS_HZ
    return np.sin(2 * np.pi * frequency_hz * time + phase)


def _run(voltage, **config):
    estimator = EstimatorRegistry.get("IpDFT")(config={"fs": FS_HZ, **config})
    return estimator.run_with_mask(voltage)


def _published_frame(frame):
    """Frozen copy of the published calculation, for in-band estimates."""
    spectrum = np.abs(np.fft.rfft(frame * np.hanning(WINDOW)))
    bins = np.fft.rfftfreq(WINDOW, d=1.0 / FS_HZ)
    low, high = np.searchsorted(bins, [40.0, 80.0])
    peak = low + int(np.argmax(spectrum[low:high]))
    left, right = spectrum[peak - 1], spectrum[peak + 1]
    sign, adjacent = (1.0, right) if right >= left else (-1.0, left)
    delta = sign * adjacent / (float(spectrum[peak]) + float(adjacent))
    return float((peak + delta) * FS_HZ / WINDOW)


@pytest.mark.parametrize(
    ("tone_hz", "estimate_hz"),
    [(58.59375, 55.3353), (60.0, 62.3196), (61.0, 62.6533), (63.4765625, 63.4757)],
)
def test_legacy_characterization_reproduces_the_biased_table(tone_hz, estimate_hz):
    # Known defect, frozen for reproducibility. Inputs match the issue: 8000
    # samples from an accumulated phase, reading the last estimate.
    phase = 2 * np.pi * np.cumsum(np.full(8000, tone_hz)) / FS_HZ
    estimate, valid = _run(np.sin(phase))
    assert estimate[-1] == pytest.approx(estimate_hz, abs=1e-4)
    assert np.mean(valid) == pytest.approx((8000 - WINDOW + 1) / 8000)


def test_default_is_bitwise_identical_to_the_published_calculation():
    rng = np.random.default_rng(291)
    voltage = _tone(60.3, samples=6000) + 0.05 * rng.standard_normal(6000)
    default, default_valid = _run(voltage)
    explicit, explicit_valid = _run(voltage, interpolation_policy="legacy-v1")
    np.testing.assert_array_equal(default, explicit)
    np.testing.assert_array_equal(default_valid, explicit_valid)
    for end in range(WINDOW - 1, voltage.size, WINDOW // 2):
        assert default[end] == _published_frame(voltage[end - WINDOW + 1 : end + 1])


def test_default_keeps_the_published_result_for_non_finite_and_silent_frames():
    # Characterization only: a rejected mask would be a better answer, but the
    # published control reports the first in-band bin for these frames.
    corrupted = _tone(60.0)
    corrupted[100] = np.nan
    for voltage in (corrupted, np.zeros(4096)):
        estimate, valid = _run(voltage)
        assert valid[WINDOW - 1]
        assert estimate[WINDOW - 1] == 5 * BIN_HZ


def test_policy_is_opt_in_and_absent_from_published_metadata():
    cls = EstimatorRegistry.get("IpDFT")
    assert cls.default_config() == {"fs": 10_000.0, "window_size": 1024}
    assert [param.name for param in cls.tuning_spec().params] == ["window_size"]


def test_formulas_match_the_hann_spectrum_across_one_bin():
    # For a periodic Hann window, |W(d)| is proportional to
    # sinc(d) / (1 - d^2), so rho = (1 + d) / (2 - d) on 0 <= d <= 1/2.
    # Then rho/(1 + rho) = (1 + d)/3, which is (1 - 2d)/3 bins too large,
    # while (2 rho - 1)/(rho + 1) = d.
    n = np.arange(WINDOW)
    periodic = np.hanning(WINDOW + 1)[:-1]
    for offset in np.linspace(0.01, 0.49, 25):
        frame = periodic * np.exp(2j * np.pi * (100 + offset) * n / WINDOW)
        magnitude = np.abs(np.fft.fft(frame))
        rho = magnitude[101] / magnitude[100]
        assert rho / (1 + rho) - offset == pytest.approx(
            (1 - 2 * offset) / 3,
            abs=1e-9,
        )
        assert (2 * rho - 1) / (rho + 1) == pytest.approx(offset, abs=1e-9)


def test_legacy_bias_follows_the_derived_sawtooth():
    for tone_hz in np.linspace(6.05, 6.95, 19) * BIN_HZ:
        position = tone_hz / BIN_HZ
        offset = position - round(position)
        expected = np.copysign((1 - 2 * abs(offset)) / 3 * BIN_HZ, offset)
        estimate, _ = _run(_tone(tone_hz, samples=WINDOW))
        # Real tones add a small image term that the derivation neglects.
        assert estimate[-1] - tone_hz == pytest.approx(expected, abs=0.012)


@pytest.mark.parametrize(
    "tone_hz",
    [47.3, 49.2, 50.0, 50.8, 52.7, 57.3, 58.59375, 59.2, 60.0, 61.0, 62.7, 63.4765625],
)
def test_hann_policy_is_accurate_on_clean_tones(tone_hz):
    for phase in np.arange(8) * np.pi / 4:
        voltage = _tone(tone_hz, phase=phase)
        estimate, valid = _run(voltage, interpolation_policy="hann-v1")
        _, legacy_valid = _run(voltage)
        np.testing.assert_array_equal(valid, legacy_valid)
        assert np.flatnonzero(valid)[0] == WINDOW - 1
        assert np.all(valid[WINDOW - 1 :])
        assert np.max(np.abs(estimate[valid] - tone_hz)) < CLEAN_TOLERANCE_HZ


@pytest.mark.parametrize("start_hz", [50.0, 60.0])
@pytest.mark.parametrize("ramp_hz_s", [-1.0, 1.0])
def test_hann_policy_tracks_the_frame_centre_on_a_ramp(start_hz, ramp_hz_s):
    time = np.arange(12_000) / FS_HZ
    voltage = np.sin(2 * np.pi * (start_hz * time + 0.5 * ramp_hz_s * time**2))
    estimate, valid = _run(voltage, interpolation_policy="hann-v1")
    legacy, legacy_valid = _run(voltage)
    np.testing.assert_array_equal(valid, legacy_valid)
    assert np.mean(valid) == pytest.approx((12_000 - WINDOW + 1) / 12_000)
    ends = np.arange(WINDOW - 1, time.size, WINDOW // 2)
    centre_hz = start_hz + ramp_hz_s * (time[ends] - (WINDOW - 1) / 2 / FS_HZ)
    assert np.max(np.abs(estimate[ends] - centre_hz)) < 0.02
    assert np.max(np.abs(legacy[ends] - centre_hz)) > 1.0


@pytest.mark.parametrize("tone_hz", [50.0, 60.0])
def test_hann_policy_reduces_error_on_a_noisy_tone(tone_hz):
    rng = np.random.default_rng(291_100)
    voltage = _tone(tone_hz, samples=12_000)
    voltage += np.sqrt(0.5) * 0.1 * rng.standard_normal(voltage.size)  # 20 dB SNR
    estimate, valid = _run(voltage, interpolation_policy="hann-v1")
    legacy, legacy_valid = _run(voltage)
    np.testing.assert_array_equal(valid, legacy_valid)
    rmse = np.sqrt(np.mean((estimate[valid] - tone_hz) ** 2))
    legacy_rmse = np.sqrt(np.mean((legacy[valid] - tone_hz) ** 2))
    assert rmse < 0.1 < 1.0 < legacy_rmse


@pytest.mark.parametrize("policy", ["legacy-v1", "hann-v1"])
def test_known_limit_out_of_band_and_silent_frames_stay_valid(policy):
    # Characterization of an inherited limit: neither policy rejects a frame
    # without an in-band tone, so valid=True does not certify the estimate.
    # Silence reads the first in-band bin (48.83 Hz). A 100 Hz tone falls back
    # to the 60 Hz nominal. A 39 Hz tone does so only under hann-v1.
    cases = (
        (np.zeros(2048), 5 * BIN_HZ),
        (_tone(100.0, samples=2048), 60.0),
        (_tone(39.0, samples=2048), 60.0 if policy == "hann-v1" else 42.3002),
    )
    for voltage, documented_hz in cases:
        estimate, valid = _run(voltage, interpolation_policy=policy)
        assert np.all(valid[WINDOW - 1 :])
        assert estimate[-1] == pytest.approx(documented_hz, abs=1e-4)


def test_known_limit_hann_policy_needs_enough_cycles():
    # 256 samples hold about 1.5 cycles at 60 Hz. The image then dominates.
    errors = [
        abs(
            _run(
                _tone(60.0, samples=256, phase=phase),
                window_size=256,
                interpolation_policy="hann-v1",
            )[0][-1]
            - 60.0,
        )
        for phase in np.arange(8) * np.pi / 4
    ]
    assert max(errors) > 0.5


def test_window_sweep_covers_a_multi_frame_counterexample():
    # A single-frame sweep understated this error (review of #298).
    path = Path(__file__).parents[2] / "docs/next/evidencia/ipdft291-ventanas.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        rows = {
            (int(row["window_samples"]), row["policy"]): row
            for row in csv.DictReader(stream)
        }
    voltage = _tone(53.95, samples=4 * 256, phase=3.534)
    estimate, valid = _run(voltage, window_size=256, interpolation_policy="hann-v1")
    error = np.max(np.abs(estimate[valid] - 53.95))
    assert error == pytest.approx(1.2169, abs=2e-3)
    assert float(rows[256, "hann-v1"]["max_abs_error_hz"]) >= error - 2e-3
    # The committed worst case must also be reachable through the public API.
    for (window, policy), row in rows.items():
        tone_hz = float(row["worst_tone_hz"])
        voltage = _tone(
            tone_hz,
            samples=int(row["record_samples"]),
            phase=float(row["worst_phase_rad"]),
        )
        estimate, valid = _run(
            voltage,
            window_size=window,
            interpolation_policy=policy,
        )
        assert np.max(np.abs(estimate[valid] - tone_hz)) == pytest.approx(
            float(row["max_abs_error_hz"]),
            abs=2e-5,
        )


def test_unknown_policy_is_rejected():
    with pytest.raises(ValueError, match="interpolation_policy"):
        _run(_tone(60.0), interpolation_policy="rectangular")
