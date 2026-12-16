"""Explicit-time alignment and metric mask behavior for synthetic PMU phasors."""

from dataclasses import replace

import numpy as np

from openfreqbench.application.phasors import (
    align_phasor_reports,
    synthetic_phasor_reference,
)


def _evaluate(reference, *, report_time, represented_time, estimate_phasor, valid=True):
    return align_phasor_reports(
        reference,
        report_time_s=[report_time],
        represented_time_s=[represented_time],
        estimate_phasor_v_rms=[estimate_phasor],
        estimate_frequency_hz=[60.0],
        estimate_rocof_hz_s=[0.0],
        report_valid_mask=[valid],
    )


def test_phasor_reference_declares_rms_base_phase_sync_and_rate():
    reference = synthetic_phasor_reference(
        report_rate_hz=50.0,
        duration_s=0.2,
        voltage_base_v_rms=120.0,
    )
    assert reference.report_rate_hz == 50.0
    assert reference.voltage_base_v_rms == 120.0
    assert "cosine" in reference.phase_convention
    assert "shared" in reference.channel_synchronization
    assert reference.phasor_v_rms[0] == 120.0 + 0.0j


def test_identical_phasors_have_zero_tve_and_one_percent_magnitude_error():
    reference = synthetic_phasor_reference(report_rate_hz=50.0, duration_s=0.1)
    expected = _evaluate(
        reference,
        report_time=0.02,
        represented_time=0.02,
        estimate_phasor=reference.phasor_v_rms[1],
    )
    np.testing.assert_allclose(expected.tve_pct, [0.0], atol=1e-12)
    scaled = _evaluate(
        reference,
        report_time=0.02,
        represented_time=0.02,
        estimate_phasor=reference.phasor_v_rms[1] * 1.01,
    )
    np.testing.assert_allclose(scaled.tve_pct, [1.0], atol=1e-12)
    np.testing.assert_allclose(scaled.fe_hz, [0.0])
    np.testing.assert_allclose(scaled.rfe_hz_s, [0.0])


def test_delivery_delay_and_representation_time_are_reported_separately():
    reference = synthetic_phasor_reference(
        report_rate_hz=10.0,
        duration_s=0.3,
        frequency_hz=59.0,
    )
    result = _evaluate(
        reference,
        report_time=0.2,
        represented_time=0.1,
        estimate_phasor=reference.phasor_v_rms[1],
    )
    np.testing.assert_allclose(result.availability_delay_s, [0.1])
    np.testing.assert_allclose(result.represented_time_s, [0.1])
    np.testing.assert_allclose(result.tve_pct, [0.0], atol=1e-12)


def test_report_is_never_shifted_to_find_a_better_test_signal_match():
    reference = synthetic_phasor_reference(
        report_rate_hz=10.0,
        duration_s=0.3,
        frequency_hz=59.0,
    )
    # This estimate represents 0.1 s but is incorrectly labeled as representing
    # 0.2 s. Alignment follows that explicit label and keeps the resulting error.
    mislabeled = _evaluate(
        reference,
        report_time=0.2,
        represented_time=0.2,
        estimate_phasor=reference.phasor_v_rms[1],
    )
    assert mislabeled.tve_pct[0] > 50.0
    assert mislabeled.status[0] == "comparable"


def test_zero_reference_and_missing_report_have_explicit_states():
    reference = synthetic_phasor_reference(report_rate_hz=10.0, duration_s=0.2)
    phasors = reference.phasor_v_rms.copy()
    phasors[1] = 0.0j
    zero_reference = replace(reference, phasor_v_rms=phasors)
    zero_result = _evaluate(
        zero_reference,
        report_time=0.1,
        represented_time=0.1,
        estimate_phasor=1.0 + 0.0j,
    )
    assert zero_result.status[0] == "zero_reference_magnitude"
    assert not zero_result.comparable_mask[0]
    assert np.isnan(zero_result.tve_pct[0])

    missing = align_phasor_reports(
        reference,
        report_time_s=[],
        represented_time_s=[],
        estimate_phasor_v_rms=[],
        estimate_frequency_hz=[],
        estimate_rocof_hz_s=[],
        report_valid_mask=[],
    )
    assert missing.overall_status == "missing_report"
    assert missing.status.size == 0


def test_invalid_report_and_unmatched_time_preserve_missing_mask():
    reference = synthetic_phasor_reference(report_rate_hz=10.0, duration_s=0.2)
    result = align_phasor_reports(
        reference,
        report_time_s=[0.0, 0.11],
        represented_time_s=[0.0, 0.11],
        estimate_phasor_v_rms=[reference.phasor_v_rms[0], reference.phasor_v_rms[1]],
        estimate_frequency_hz=[60.0, 60.0],
        estimate_rocof_hz_s=[0.0, 0.0],
        report_valid_mask=[False, True],
    )
    assert result.status.tolist() == ["report_invalid", "no_matching_reference"]
    assert not result.comparable_mask.any()
    assert np.isnan(result.tve_pct).all()


def test_reference_mask_is_intersected_with_report_validity():
    reference = synthetic_phasor_reference(report_rate_hz=10.0, duration_s=0.2)
    result = align_phasor_reports(
        reference,
        report_time_s=[0.1],
        represented_time_s=[0.1],
        estimate_phasor_v_rms=[reference.phasor_v_rms[1]],
        estimate_frequency_hz=[60.0],
        estimate_rocof_hz_s=[0.0],
        report_valid_mask=[True],
        reference_valid_mask=[True, False, True],
    )
    assert result.status.tolist() == ["reference_invalid"]
    assert not result.comparable_mask[0]
