"""Provenance-aware comparison of native and frequency-derived RoCoF."""

import numpy as np
import pytest

from openfreqbench.metrics.rocof_comparison import compare_rocof


def _ramp():
    time_s = np.arange(101) / 100
    frequency_hz = 50.0 + 2.0 * time_s
    return time_s, frequency_hz


def test_two_hz_per_second_ramp_has_exact_interior_derivative():
    time_s, frequency_hz = _ramp()
    result = compare_rocof(
        time_s,
        frequency_hz,
        np.ones(time_s.shape, dtype=bool),
        frequency_source="physical frequency reference",
        native_rocof_hz_s=np.full(time_s.shape, 2.0),
        native_valid=np.ones(time_s.shape, dtype=bool),
    )
    assert np.allclose(result.derived.values_hz_s[1:-1], 2.0)
    assert result.rmse_hz_s == pytest.approx(0.0)
    assert result.native.source == "native estimator RoCoF"
    assert result.derived.source.startswith(
        "time derivative of physical frequency reference",
    )


def test_phase_discontinuity_masks_derivative_support_without_infinite_reference():
    time_s, frequency_hz = _ramp()
    phase = np.zeros(time_s.shape)
    phase[51:] += 2 * np.pi
    result = compare_rocof(
        time_s,
        frequency_hz,
        np.ones(time_s.shape, dtype=bool),
        frequency_source="reference",
        native_rocof_hz_s=np.full(time_s.shape, 2.0),
        native_valid=np.ones(time_s.shape, dtype=bool),
        phase_rad=phase,
    )
    assert np.flatnonzero(result.phase_jump_intervals).tolist() == [50]
    assert result.derived.excluded_phase_support[50:52].all()
    assert not result.derived.valid[50:52].any()
    assert np.isnan(result.derived.values_hz_s[50:52]).all()
    assert np.isfinite(result.derived.values_hz_s[result.derived.valid]).all()
    assert result.common_coverage == result.derived_coverage


def test_missing_native_output_is_not_replaced_and_coverages_are_separate():
    time_s, frequency_hz = _ramp()
    result = compare_rocof(
        time_s,
        frequency_hz,
        np.ones(time_s.shape, dtype=bool),
        frequency_source="physical reference",
    )
    assert result.native is None
    assert result.native_coverage == result.common_coverage == 0
    assert result.derived_coverage == time_s.size
    assert result.rmse_hz_s is None


def test_native_outputs_are_aligned_only_across_valid_source_pairs():
    time_s, frequency_hz = _ramp()
    native_t = time_s[::2]
    native = np.full(native_t.shape, 2.0)
    native_mask = np.ones(native_t.shape, dtype=bool)
    native_mask[2] = False
    result = compare_rocof(
        time_s,
        frequency_hz,
        np.ones(time_s.shape, dtype=bool),
        frequency_source="physical reference",
        native_rocof_hz_s=native,
        native_valid=native_mask,
        native_time_s=native_t,
    )
    assert result.native_coverage < time_s.size
    assert not result.native.valid[4]
    assert not result.native.valid[3]
    assert result.common_coverage == int(np.count_nonzero(result.comparison_valid))
