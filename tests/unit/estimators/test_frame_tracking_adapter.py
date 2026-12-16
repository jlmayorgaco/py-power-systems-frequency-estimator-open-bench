"""Tests for causal phase-to-frame adaptation without reference feedback."""

import numpy as np
import pytest

from openfreqbench.estimators.frame_tracking import PhaseFrameTracker
from openfreqbench.estimators.monophasic.f0_pll.srf_pll import SRFPLLEstimator

FS_HZ = 10_000.0


def _run_frames(signal, t, *, window_s=0.5):
    tracker = PhaseFrameTracker(
        SRFPLLEstimator(config={"fs": FS_HZ}),
        fs_hz=FS_HZ,
        window_s=window_s,
        report_rate_hz=10.0,
        voltage_base_v_rms=120.0,
    )
    return [
        frame
        for value, timestamp in zip(signal, t)
        if (frame := tracker.update(float(value), float(timestamp))) is not None
    ]


def test_frame_reports_keep_support_representation_and_availability_distinct():
    t = np.arange(20_000, dtype=float) / FS_HZ
    voltage = np.sqrt(2.0) * np.sin(2 * np.pi * 60.0 * t + 0.2)
    frames = _run_frames(voltage, t)
    assert frames
    assert not frames[0].valid  # the first frame still contains estimator startup
    with pytest.raises(ValueError, match="valid frame"):
        frames[0].to_pmu_output()
    for frame in frames[1:]:
        assert frame.valid
        assert frame.available_time_s == pytest.approx(frame.support_end_s)
        assert frame.represented_time_s == pytest.approx(
            (frame.support_start_s + frame.support_end_s) / 2,
        )
        assert frame.available_time_s > frame.represented_time_s
        assert frame.availability_age_s == pytest.approx(
            frame.available_time_s - frame.represented_time_s,
        )


def test_srf_phase_and_peak_amplitude_form_explicit_cosine_reference_rms_phasor():
    phase0 = 0.4
    t = np.arange(20_000, dtype=float) / FS_HZ
    voltage = np.sqrt(2.0) * np.sin(2 * np.pi * 60.0 * t + phase0)
    frame = _run_frames(voltage, t)[-1]
    assert frame.phasor_v_rms is not None
    packet = frame.to_pmu_output()
    assert packet.timestamp == frame.represented_time_s and packet.t_delivery is None
    assert packet.samples == (
        frame.frequency_hz,
        frame.phasor_v_rms.real,
        frame.phasor_v_rms.imag,
        frame.rocof_hz_s,
    )
    with pytest.raises(ValueError, match="Delivery"):
        frame.to_pmu_output(delivery_s=frame.represented_time_s)
    assert abs(abs(frame.phasor_v_rms) - 120.0) / 120.0 < 0.05
    expected_phase = (
        phase0 - np.pi / 2 + 2 * np.pi * 60.0 * frame.represented_time_s
    ) % (2 * np.pi)
    phase_error = (np.angle(frame.phasor_v_rms) - expected_phase + np.pi) % (
        2 * np.pi
    ) - np.pi
    # This is a local synthetic phase characterization, not a standard limit.
    assert abs(phase_error) < 0.1


def test_causal_quadratic_phase_fit_reports_ramp_frequency_and_rocof_at_center():
    t = np.arange(20_000, dtype=float) / FS_HZ
    frequency = 60.0 + 2.0 * t
    phase = 2 * np.pi * np.r_[0.0, np.cumsum(frequency[:-1]) / FS_HZ]
    frame = _run_frames(np.sin(phase), t)[-1]
    assert frame.valid
    assert frame.frequency_hz == pytest.approx(
        60.0 + 2.0 * frame.represented_time_s,
        abs=0.01,
    )
    assert frame.rocof_hz_s == pytest.approx(2.0, abs=0.01)
    assert frame.support_end_s == pytest.approx(frame.available_time_s)


def test_invalid_input_grid_and_frame_geometry_are_rejected():
    estimator = SRFPLLEstimator(config={"fs": FS_HZ})
    tracker = PhaseFrameTracker(
        estimator,
        fs_hz=FS_HZ,
        window_s=0.5,
        report_rate_hz=10.0,
        voltage_base_v_rms=120.0,
    )
    tracker.update(0.0, 0.0)
    with pytest.raises(ValueError, match="match the configured sample rate"):
        tracker.update(0.1, 0.00011)
    with pytest.raises(ValueError, match="integer hop"):
        PhaseFrameTracker(
            SRFPLLEstimator(config={"fs": FS_HZ}),
            fs_hz=FS_HZ,
            window_s=0.5,
            report_rate_hz=7.0,
            voltage_base_v_rms=120.0,
        )
