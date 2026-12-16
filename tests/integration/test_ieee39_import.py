"""Local IEEE39 fixtures preserve event and origin identities without ANDES."""

import csv

import pytest

from openfreqbench.adapters.ieee39 import (
    IEEE39_EVENTS,
    load_ieee39_capture,
    partition_sources,
    require_voltage_samples,
)


def _fixture(tmp_path, event, source_mode, seed):
    path = tmp_path / f"{event.event_id}-{source_mode}-{seed}.csv"
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=[
                "time_s",
                "frequency_hz",
                "rocof_hz_s",
                "event_id",
                "event_type",
                "source_mode",
            ],
        )
        writer.writeheader()
        for index in range(4):
            writer.writerow(
                {
                    "time_s": index * 0.0001,
                    "frequency_hz": 60.0 - 0.01 * index,
                    "rocof_hz_s": -1.0,
                    "event_id": event.event_id,
                    "event_type": event.event_type,
                    "source_mode": source_mode,
                },
            )
    metadata = {
        "event_id": event.event_id,
        "event_type": event.event_type,
        "seed": seed,
        "network": "IEEE39",
        "network_version": None,
        "source_mode": source_mode,
        "source_failure_reason": (
            "ANDES unavailable; used synthetic fallback"
            if source_mode == "synthetic_fallback"
            else None
        ),
        "fs_hz": 10_000.0,
        "frequency_scope": (
            "bus-frequency aggregate"
            if source_mode == "andes_dynamic"
            else "synthetic model frequency"
        ),
        "frequency_buses": (
            ("unknown from source",) if source_mode == "andes_dynamic" else ()
        ),
    }
    return load_ieee39_capture(path, metadata)


def test_each_of_four_events_keeps_its_identity(tmp_path):
    captures = [
        _fixture(tmp_path, event, "synthetic_fallback", 40 + index)
        for index, event in enumerate(IEEE39_EVENTS)
    ]
    assert [capture.event.event_id for capture in captures] == [
        event.event_id for event in IEEE39_EVENTS
    ]
    assert len({capture.identity_sha256 for capture in captures}) == 4
    assert all(capture.network == "IEEE39" for capture in captures)
    assert all(capture.fs_hz == pytest.approx(10_000) for capture in captures)
    assert all(
        capture.frequency_hz is not None and capture.rocof_hz_s is not None
        for capture in captures
    )


def test_dynamic_and_synthetic_sources_are_separate_and_failure_reason_is_retained(
    tmp_path,
):
    event = IEEE39_EVENTS[0]
    dynamic = _fixture(tmp_path, event, "andes_dynamic", 51)
    fallback = _fixture(tmp_path, event, "synthetic_fallback", 51)
    groups = partition_sources([dynamic, fallback])
    assert len(groups["andes_dynamic"]) == len(groups["synthetic_fallback"]) == 1
    assert dynamic.identity_sha256 != fallback.identity_sha256
    assert (
        fallback.source_failure_reason == "ANDES unavailable; used synthetic fallback"
    )


def test_bus_frequency_does_not_substitute_for_missing_voltage(tmp_path):
    capture = _fixture(tmp_path, IEEE39_EVENTS[1], "andes_dynamic", 61)
    assert capture.frequency_scope == "bus-frequency aggregate"
    assert "voltage_pu" not in capture.available_variables
    with pytest.raises(ValueError, match="requires voltage_pu"):
        require_voltage_samples(capture, "ZCD")


def test_csv_source_mode_must_match_manifest_metadata(tmp_path):
    path = tmp_path / "source-mismatch.csv"
    path.write_text(
        "time_s,frequency_hz,event_id,event_type,source_mode\n"
        "0,60,IEEE39_FAULT_3PH_CLEAR,three_phase_fault,andes_dynamic\n"
        "0.0001,60,IEEE39_FAULT_3PH_CLEAR,three_phase_fault,synthetic_fallback\n",
    )
    event = IEEE39_EVENTS[0]
    metadata = {
        "event_id": event.event_id,
        "event_type": event.event_type,
        "seed": 1,
        "network": "IEEE39",
        "source_mode": "andes_dynamic",
        "fs_hz": 10_000,
    }
    with pytest.raises(ValueError, match="disagree for source_mode"):
        load_ieee39_capture(path, metadata)
