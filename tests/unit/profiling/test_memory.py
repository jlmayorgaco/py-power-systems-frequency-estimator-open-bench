"""Scoped resource tracking reports sampled RSS and object estimates safely."""

import gc
import tracemalloc

import pytest

from openfreqbench.profiling import memory
from openfreqbench.profiling.memory import track_peak_resources


def test_scope_records_resource_peaks_and_estimate():
    resources = {}
    with track_peak_resources(resources, sample_interval_s=0.001):
        retained = [[index] for index in range(20_000)]
        assert retained
    assert resources["rss_peak_bytes"] is None or resources["rss_peak_bytes"] > 0
    assert resources["obj_peak_bytes"] >= resources["obj_start_bytes_estimated"]
    assert resources["obj_delta_peak_bytes_estimated"] >= 0
    assert "estimate" in resources["memory_measurement"]


def test_scope_records_measurements_even_when_body_raises():
    resources = {}
    with (
        pytest.raises(RuntimeError, match="scope failed"),
        track_peak_resources(resources),
    ):
        raise RuntimeError("scope failed")
    assert "rss_peak_bytes" in resources
    assert "obj_peak_bytes" in resources


def test_unavailable_rss_is_explicit_and_global_gc_trace_state_is_preserved(
    monkeypatch,
):
    gc_enabled = gc.isenabled()
    trace_active = tracemalloc.is_tracing()
    monkeypatch.setattr(memory, "_rss_bytes", lambda: None)
    resources = {}
    with track_peak_resources(resources):
        pass
    assert resources["rss_peak_bytes"] is None
    assert gc.isenabled() is gc_enabled
    assert tracemalloc.is_tracing() is trace_active


def test_invalid_sampling_interval_is_rejected():
    with (
        pytest.raises(ValueError, match="positive"),
        track_peak_resources({}, sample_interval_s=0),
    ):
        pass
