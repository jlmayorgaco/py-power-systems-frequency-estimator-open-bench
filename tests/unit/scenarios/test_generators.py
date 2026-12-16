"""Analytic frequency-step generator contract tests."""

import numpy as np
import pytest

from openfreqbench.scenarios.generators import (
    apply_voltage_events,
    generate_distorted_tone,
    generate_frequency_ramp,
    generate_frequency_step,
    generate_linear_chirp,
    inject_noise_and_dc,
)


def test_multi_step_frequency_truth_and_event_markers_are_analytic():
    signal, truth = generate_frequency_step(
        f0_hz=60.0,
        steps=[(0.25, 1.0), (0.5, -2.0)],
        fs_hz=1000.0,
        duration_s=1.0,
        amplitude=0.7,
        phase0=0.2,
        seed=7,
    )
    t = truth["t"].to_numpy()
    expected_frequency = np.where(t < 0.25, 60.0, np.where(t < 0.5, 61.0, 59.0))
    np.testing.assert_array_equal(truth["f_true_hz"], expected_frequency)
    expected_phase = 0.2 + 2 * np.pi * (
        60.0 * t + np.maximum(0.0, t - 0.25) - 2.0 * np.maximum(0.0, t - 0.5)
    )
    np.testing.assert_allclose(truth["phi_true_rad"], expected_phase, atol=1e-12)
    np.testing.assert_allclose(signal, 0.7 * np.sin(expected_phase), atol=1e-12)
    assert truth.loc[truth["step_event"], "step_event_id"].tolist() == [0, 1]
    assert truth["rocof_true_hz_s"].iloc[250] != truth["rocof_true_hz_s"].iloc[250]
    assert truth["rocof_true_hz_s"].iloc[249] == 0.0
    assert truth.attrs["seed"] == 7
    assert truth.attrs["noise"] is None


def test_non_grid_event_phase_is_integrated_without_quantizing_event_time():
    _, truth = generate_frequency_step(
        f0_hz=50.0,
        steps=[(0.2513, 2.0)],
        fs_hz=1000.0,
        duration_s=0.5,
    )
    t = truth["t"].to_numpy()
    exact_phase = 2 * np.pi * (50.0 * t + 2.0 * np.maximum(0.0, t - 0.2513))
    np.testing.assert_allclose(truth["phi_true_rad"], exact_phase, atol=1e-12)
    assert truth.loc[252, "step_event"]
    assert truth.loc[252, "t"] > 0.2513


def test_phase_reset_is_explicit_and_default_is_phase_continuous():
    _, continuous = generate_frequency_step(
        f0_hz=60.0,
        steps=[(0.25, 1.0)],
        fs_hz=1000.0,
        duration_s=0.5,
        phase0=0.4,
    )
    _, reset = generate_frequency_step(
        f0_hz=60.0,
        steps=[(0.25, 1.0)],
        fs_hz=1000.0,
        duration_s=0.5,
        phase0=0.4,
        phase_continuous=False,
    )
    assert continuous.loc[250, "phi_true_rad"] == pytest.approx(
        0.4 + 2 * np.pi * 60 * 0.25,
    )
    assert reset.loc[250, "phi_true_rad"] == pytest.approx(0.4)
    assert continuous.attrs["phase_continuous"] is True
    assert reset.attrs["phase_continuous"] is False


def test_same_seed_is_repeatable_and_does_not_add_noise_by_default():
    kwargs = dict(
        f0_hz=60.0,
        steps=[(0.2, 0.5)],
        fs_hz=2000.0,
        duration_s=0.5,
        seed=123,
    )
    signal_a, truth_a = generate_frequency_step(**kwargs)
    signal_b, truth_b = generate_frequency_step(**kwargs)
    np.testing.assert_array_equal(signal_a, signal_b)
    assert truth_a.equals(truth_b)
    assert truth_a.attrs["noise"] is None


@pytest.mark.parametrize(
    "kwargs",
    [
        {"f0_hz": 60.0, "steps": [(0.0, 1.0)], "fs_hz": 1000.0, "duration_s": 1.0},
        {"f0_hz": 60.0, "steps": [(0.2, -60.0)], "fs_hz": 1000.0, "duration_s": 1.0},
        {
            "f0_hz": 60.0,
            "steps": [(0.2, 1.0), (0.2, 2.0)],
            "fs_hz": 1000.0,
            "duration_s": 1.0,
        },
        {"f0_hz": 60.0, "steps": [(0.2, 1.0)], "fs_hz": 100.0, "duration_s": 1.0},
        {"f0_hz": 60.0, "steps": [], "fs_hz": 100.0, "duration_s": 1.0},
        {"f0_hz": 60.0, "steps": [(0.9999, 1.0)], "fs_hz": 1000.0, "duration_s": 1.0},
    ],
)
def test_invalid_step_parameters_are_rejected(kwargs):
    with pytest.raises(ValueError):
        generate_frequency_step(**kwargs)


def test_phase_continuity_flag_must_be_boolean():
    with pytest.raises(ValueError, match="must be a boolean"):
        generate_frequency_step(
            f0_hz=60.0,
            steps=[],
            fs_hz=1000.0,
            duration_s=1.0,
            phase_continuous=1,
        )


def test_linear_ramp_truth_frequency_rocof_and_phase_derivative():
    signal, truth = generate_frequency_ramp(
        f0_hz=60.0,
        rocof_hz_s=2.0,
        fs_hz=1000.0,
        duration_s=1.0,
        amplitude=0.8,
        phase0=0.3,
        seed=9,
    )
    t = truth["t"].to_numpy()
    np.testing.assert_allclose(truth["f_true_hz"], 60.0 + 2.0 * t, atol=1e-12)
    np.testing.assert_array_equal(truth["rocof_true_hz_s"], 2.0)
    phase_derivative_hz = np.gradient(truth["phi_true_rad"], t) / (2 * np.pi)
    np.testing.assert_allclose(
        phase_derivative_hz[1:-1],
        truth["f_true_hz"].to_numpy()[1:-1],
        atol=1e-10,
    )
    np.testing.assert_allclose(
        np.gradient(truth["f_true_hz"], t)[1:-1],
        2.0,
        atol=1e-10,
    )
    np.testing.assert_allclose(signal, 0.8 * np.sin(truth["phi_true_rad"]), atol=1e-12)
    assert truth.attrs["rocof_units"] == "Hz/s"
    assert truth.attrs["noise"] is None


def test_clipped_ramp_keeps_phase_continuous_and_reports_actual_rocof():
    _, truth = generate_frequency_ramp(
        f0_hz=60.0,
        rocof_hz_s=10.0,
        fs_hz=1000.0,
        duration_s=1.0,
        clip_hz=(45.0, 65.0),
    )
    t = truth["t"].to_numpy()
    expected_phase_cycles = np.where(
        t <= 0.5,
        60.0 * t + 5.0 * t**2,
        31.25 + 65.0 * (t - 0.5),
    )
    np.testing.assert_allclose(
        truth["phi_true_rad"],
        2 * np.pi * expected_phase_cycles,
        atol=1e-12,
    )
    np.testing.assert_array_equal(truth.loc[truth["t"] > 0.5, "rocof_true_hz_s"], 0.0)
    assert truth.attrs["clip_hz"] == [45.0, 65.0]


def test_linear_chirp_truth_uses_frame_midpoints_and_exact_phase():
    signal, truth = generate_linear_chirp(
        f_start_hz=50.0,
        f_end_hz=60.0,
        fs_hz=1000.0,
        duration_s=1.0,
        amplitude=0.6,
        phase0=0.3,
        seed=4,
    )
    t = truth["t"].to_numpy()
    assert t[0] == pytest.approx(0.0005)
    assert t[-1] == pytest.approx(0.9995)
    assert truth.attrs["frame_time_convention"] == "one-sample frame midpoint"
    np.testing.assert_allclose(truth["f_true_hz"], 50.0 + 10.0 * t, atol=1e-12)
    np.testing.assert_array_equal(truth["rocof_true_hz_s"], 10.0)
    phase_derivative_hz = np.gradient(truth["phi_true_rad"], t) / (2 * np.pi)
    np.testing.assert_allclose(
        phase_derivative_hz[1:-1],
        truth["f_true_hz"].to_numpy()[1:-1],
        atol=1e-10,
    )
    np.testing.assert_allclose(np.gradient(truth["f_true_hz"], t), 10.0, atol=1e-10)
    np.testing.assert_allclose(signal, 0.6 * np.sin(truth["phi_true_rad"]), atol=1e-12)
    assert truth.attrs["noise"] is None


def test_distorted_tone_thd_excludes_interharmonics_and_truth_is_fundamental_only():
    signal, truth = generate_distorted_tone(
        f0_hz=50.0,
        fs_hz=1000.0,
        duration_s=1.0,
        harmonics=[(2, 0.2, 0.1), (3, 0.1, -0.2)],
        interharmonics=[(125.0, 0.05, 0.4)],
        amplitude_drift_pu_s=0.02,
        seed=11,
    )
    assert np.isfinite(signal).all()
    np.testing.assert_array_equal(truth["f_true_hz"], 50.0)
    np.testing.assert_array_equal(truth["rocof_true_hz_s"], 0.0)
    np.testing.assert_allclose(
        truth["fundamental_amplitude_pu"],
        1.0 + 0.02 * truth["t"],
    )
    spectrum = 2.0 * np.abs(np.fft.rfft(signal)) / len(signal)
    frequencies = np.fft.rfftfreq(len(signal), 1 / 1000.0)
    fundamental_amp = spectrum[np.argmin(np.abs(frequencies - 50.0))]
    harmonic_amps = [
        spectrum[np.argmin(np.abs(frequencies - target))] for target in (100.0, 150.0)
    ]
    measured_thd = np.sqrt(sum(value**2 for value in harmonic_amps)) / fundamental_amp
    assert measured_thd == pytest.approx(truth.attrs["thd"], abs=1e-3)
    assert truth.attrs["thd"] == pytest.approx(np.sqrt(0.2**2 + 0.1**2))
    assert truth.attrs["truth_scope"].startswith("fundamental")


def test_distortion_config_rejects_harmonics_misnamed_as_interharmonics():
    with pytest.raises(ValueError, match="integer multiples"):
        generate_distorted_tone(
            f0_hz=50.0,
            fs_hz=1000.0,
            duration_s=1.0,
            interharmonics=[(100.0, 0.1, 0.0)],
        )


@pytest.mark.parametrize("color", ["white", "pink", "ar1"])
def test_noise_injector_meets_snr_and_preserves_truth(color):
    base, truth = generate_frequency_ramp(
        f0_hz=60.0,
        rocof_hz_s=1.0,
        fs_hz=1000.0,
        duration_s=1.0,
    )
    truth_before = truth.copy(deep=True)
    noisy, annotated_truth = inject_noise_and_dc(
        base,
        truth,
        snr_db=30.0,
        dc_offset=0.02,
        color=color,
        seed=19,
    )
    noise = noisy - base - 0.02
    signal_ac = base - np.mean(base)
    measured_snr = 10 * np.log10(np.mean(signal_ac**2) / np.mean(noise**2))
    assert measured_snr == pytest.approx(30.0, abs=0.3)
    assert np.array_equal(truth.to_numpy(), truth_before.to_numpy())
    assert annotated_truth.equals(truth)
    assert annotated_truth.attrs["noise_injection"]["seed"] == 19
    assert annotated_truth.attrs["noise_injection"]["color"] == color
    assert annotated_truth.attrs["noise_injection"]["dc_offset"] == 0.02


def test_noise_injector_is_repeatable_and_noise_is_opt_in():
    base, truth = generate_frequency_ramp(
        f0_hz=60.0,
        rocof_hz_s=0.0,
        fs_hz=1000.0,
        duration_s=1.0,
    )
    unchanged, annotated = inject_noise_and_dc(base, truth)
    np.testing.assert_array_equal(unchanged, base)
    assert annotated.equals(truth)
    assert annotated.attrs["noise_injection"]["snr_db"] is None
    first, _ = inject_noise_and_dc(base, truth, snr_db=30.0, seed=19)
    second, _ = inject_noise_and_dc(base, truth, snr_db=30.0, seed=19)
    other, _ = inject_noise_and_dc(base, truth, snr_db=30.0, seed=20)
    np.testing.assert_array_equal(first, second)
    assert not np.array_equal(first, other)


def test_voltage_sag_swell_events_are_annotated_on_frame_midpoints():
    base, truth = generate_frequency_ramp(
        f0_hz=60.0,
        rocof_hz_s=0.0,
        fs_hz=1000.0,
        duration_s=1.0,
    )
    signal, event_truth, events_df = apply_voltage_events(
        base,
        truth,
        events=[(0.25, 0.5, 0.5), (0.5, 0.75, 1.2)],
    )
    np.testing.assert_array_equal(event_truth["f_true_hz"], truth["f_true_hz"])
    np.testing.assert_array_equal(
        event_truth["rocof_true_hz_s"],
        truth["rocof_true_hz_s"],
    )
    np.testing.assert_allclose(
        event_truth["event_amplitude_scale"],
        np.where(
            (event_truth["t"] >= 0.25) & (event_truth["t"] < 0.5),
            0.5,
            np.where((event_truth["t"] >= 0.5) & (event_truth["t"] < 0.75), 1.2, 1.0),
        ),
    )
    np.testing.assert_allclose(signal, base * event_truth["event_amplitude_scale"])
    assert events_df["type"].tolist() == ["sag", "swell"]
    assert events_df["t_start_mid"].tolist() == pytest.approx([0.25, 0.5])
    assert events_df["t_end_mid"].tolist() == pytest.approx([0.5, 0.75])
    assert event_truth.loc[500, "event_id"] == 1


def test_voltage_events_clip_at_record_edges_and_reject_ambiguous_overlap():
    base, truth = generate_frequency_ramp(
        f0_hz=60.0,
        rocof_hz_s=0.0,
        fs_hz=1000.0,
        duration_s=1.0,
    )
    _, _, edge_events = apply_voltage_events(
        base,
        truth,
        events=[(-0.0008, 0.05, 0.7), (0.95, 1.0003, 1.1)],
    )
    assert edge_events["clipped_start"].tolist() == [True, False]
    assert edge_events["clipped_end"].tolist() == [False, True]
    with pytest.raises(ValueError, match="overlapping events"):
        apply_voltage_events(base, truth, events=[(0.1, 0.4, 0.8), (0.3, 0.6, 1.2)])
