"""P03 scenario grid, data provenance, units, and event coordinates."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
import csv
import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from openfreqbench.application.paired import EventCase, PairedTrial
from openfreqbench.application.spec import ExperimentSpec
from openfreqbench.plotting.p03_scenarios import (
    P03_FIGURE1_SPECS,
    SourceKind,
    _figure,
    _resolve_rows,
    plot_p03_scenarios,
)


class _TraceStore:
    def __init__(self, scenario_id: str, seed: int = 123) -> None:
        time = np.arange(0.0, 2.01, 0.1)
        voltage = np.sin(2 * np.pi * 60 * time)
        reference = np.where(time < 0.5, 60.0, 59.8)
        case = EventCase(scenario_id, seed, 10.0, 60.0, 0.5, time, voltage, reference)
        self.trial = PairedTrial(case, case.signal_sha256(), ())
        self.info: dict[str, Any] = {
            "plan_sha256": hashlib.sha256(scenario_id.encode()).hexdigest(),
            "plan": {"scenario": {"id": scenario_id}, "seeds": [seed]},
        }

    def save(
        self,
        plan: ExperimentSpec,
        trials: Iterable[PairedTrial],
        provenance: dict[str, Any],
    ) -> None:
        raise NotImplementedError

    def metadata(self) -> dict[str, Any]:
        return self.info

    def read(self) -> Iterator[PairedTrial]:
        yield self.trial

    def verify(self) -> int:
        return 1


def _all_stores() -> tuple[dict[str, _TraceStore], dict[str, SourceKind]]:
    stores = {
        spec.scenario_id: _TraceStore(spec.scenario_id, 100 + index)
        for index, spec in enumerate(P03_FIGURE1_SPECS)
    }
    source: dict[str, SourceKind] = {
        scenario_id: "resimulated" for scenario_id in stores
    }
    return stores, source


def test_exports_six_traceable_rows_panel_data_and_accessible_svg(
    tmp_path: Path,
) -> None:
    stores, source = _all_stores()

    paths = plot_p03_scenarios(
        stores,
        tmp_path / "figure1.svg",
        source_by_scenario=source,
    )

    assert paths.svg_path.is_file()
    assert paths.panel_data_csv.is_file()
    assert paths.metadata_json.is_file()
    metadata = json.loads(paths.metadata_json.read_text(encoding="utf-8"))
    assert metadata["schema_version"] == "p03-figure1-grid-v1"
    assert [row["scenario_id"] for row in metadata["rows"]] == [
        spec.scenario_id for spec in P03_FIGURE1_SPECS
    ]
    assert [row["seed"] for row in metadata["rows"]] == list(range(100, 106))
    assert all(
        row["status"] == "present" and row["origin"] == "resimulated"
        for row in metadata["rows"]
    )
    with paths.panel_data_csv.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 6 * 21
    assert rows[0]["scenario_id"] == "IEEE_Mag_Step"
    assert rows[0]["source_kind"] == "resimulated"
    assert rows[0]["signal_sha256"] == stores["IEEE_Mag_Step"].trial.signal_sha256
    svg = paths.svg_path.read_text(encoding="utf-8")
    assert 'role="img"' in svg
    assert "<desc" in svg and "Missing TraceStore signals" in svg


def test_missing_trace_reserves_both_panels_without_signal_replacement(
    tmp_path: Path,
) -> None:
    stores, source = _all_stores()
    missing = "IEEE_Modulation"
    stores.pop(missing)
    source.pop(missing)
    rows = _resolve_rows(stores, source, {})
    figure, _ = _figure(rows)
    try:
        row_index = next(
            index
            for index, spec in enumerate(P03_FIGURE1_SPECS)
            if spec.scenario_id == missing
        )
        voltage_axis, frequency_axis = figure.axes[2 * row_index : 2 * row_index + 2]
        for axis in (voltage_axis, frequency_axis):
            assert any("Signal unavailable" in text.get_text() for text in axis.texts)
            assert not axis.lines
    finally:
        figure.clear()

    paths = plot_p03_scenarios(
        stores,
        tmp_path / "missing.svg",
        source_by_scenario=source,
    )
    metadata = json.loads(paths.metadata_json.read_text(encoding="utf-8"))
    row = next(item for item in metadata["rows"] if item["scenario_id"] == missing)
    assert row["status"] == "missing" and row["sample_count"] == 0
    assert row["missing_reason"] == "No matching TraceStore supplied"
    with paths.panel_data_csv.open(encoding="utf-8", newline="") as stream:
        data = list(csv.DictReader(stream))
    assert sum(item["scenario_id"] == missing for item in data) == 1
    assert all(item["time_s"] == "" for item in data if item["scenario_id"] == missing)


def test_units_axes_and_event_mark_coordinates_follow_versioned_specs() -> None:
    stores, source = _all_stores()
    rows = _resolve_rows(stores, source, {})
    figure, _ = _figure(rows)
    try:
        for index, spec in enumerate(P03_FIGURE1_SPECS):
            voltage_axis, frequency_axis = figure.axes[2 * index : 2 * index + 2]
            assert voltage_axis.get_ylabel() == "V [pu]"
            assert frequency_axis.get_ylabel() == "f [Hz]"
            assert (
                voltage_axis.get_xlabel() == frequency_axis.get_xlabel() == "Time [s]"
            )
            if spec.event_times_s:
                expected = spec.event_times_s[0]
                marker = next(
                    line
                    for line in voltage_axis.lines
                    if np.asarray(line.get_xdata()).shape == (2,)
                    and np.allclose(np.asarray(line.get_xdata()), [expected, expected])
                )
                np.testing.assert_array_equal(marker.get_xdata(), [expected, expected])
                assert voltage_axis.get_xlim() == spec.voltage_xlim
            assert frequency_axis.get_ylim() == spec.frequency_ylim
    finally:
        figure.clear()


def test_requires_explicit_source_and_rejects_wrong_store_identity() -> None:
    scenario = P03_FIGURE1_SPECS[0].scenario_id
    store = _TraceStore(scenario)
    with pytest.raises(ValueError, match="explicit source classification"):
        _resolve_rows({scenario: store}, {}, {})
    with pytest.raises(ValueError, match="plan does not identify"):
        _resolve_rows({scenario: _TraceStore("other")}, {scenario: "reconstructed"}, {})
