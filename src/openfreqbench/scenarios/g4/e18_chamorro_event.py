"""
openfreqbench/scenarios/g4/e18_chamorro_event.py

Loads realistic OpenDSS multi-event dataset from 'chamorro_case7_3ph.csv'.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import ClassVar, Literal

import numpy as np

from openfreqbench.scenarios._base import ScenarioOutput, ScenarioState
from openfreqbench.scenarios.adapters.opendss_scenario import OpenDSSPlaybackScenario
from openfreqbench.scenarios.common.timebase import check_seed

PlaybackKind = Literal["fixture", "simulated", "measured"]
_CASE7_SHA256_LF = "504305c01e2facb09aa2db8311ea1eae378d7fba26a974fdf9e2dade7afeae2c"


@dataclass
class ChamorroFaultScenario(OpenDSSPlaybackScenario):
    """
    Simulated Chamorro Case 7 playback with a header, time and phase voltages.

    The CSV clock determines the output sample rate. The 50 Hz setting follows
    legacy_sgsma/chamorro_run.py. It provides no independent frequency trace.
    """

    csv_path: str = "legacy_sgsma/chamorro_case7_3ph.csv"
    fs_hz: float = 150000.0
    v_column_idx: int = 1  # Assuming Phase A is column 1 (ignoring time)
    f_nom_hz: float = 50.0
    seed: int = 0
    playback_kind: PlaybackKind | None = None

    scenario_id: ClassVar[str] = "G4_E18_Chamorro_Event"

    def build(self) -> ScenarioOutput:
        """Keep the CSV clock and raw voltage, with no estimated truth channels."""
        check_seed(self.seed)
        source = Path(self.csv_path)
        if not source.is_file():
            raise FileNotFoundError(
                f"Missing Chamorro playback CSV at {source}. Supply a file with time in seconds and phase A.",
            )
        raw = source.read_bytes().replace(b"\r\n", b"\n")
        stream = BytesIO(raw)
        header = stream.readline().split(b",")
        if len(header) < 2 or not all(name.strip() for name in header):
            raise ValueError("Expected a CSV header with time and voltage columns")
        try:
            float(header[0])
        except ValueError:
            pass
        else:
            raise ValueError(
                "Expected a CSV header before numeric time and voltage samples",
            )
        digest = sha256(raw).hexdigest()
        if self.playback_kind not in (None, "fixture", "simulated", "measured"):
            raise ValueError("playback_kind must be fixture, simulated or measured")
        kind = self.playback_kind or "unknown"
        if digest == _CASE7_SHA256_LF:
            if self.playback_kind not in (None, "simulated"):
                raise ValueError("Chamorro Case 7 is a simulation")
            kind = "simulated"
        try:
            data = np.loadtxt(stream, delimiter=",", ndmin=2)
        except ValueError as exc:
            raise ValueError(
                "Expected a CSV header and numeric time and voltage columns",
            ) from exc
        if data.shape[0] < 2 or not 1 <= self.v_column_idx < data.shape[1]:
            raise ValueError(
                "CSV requires at least two rows and a voltage column after time",
            )
        t, voltage = data[:, 0], data[:, self.v_column_idx]
        if not np.isfinite(t).all() or not np.isfinite(voltage).all():
            raise ValueError("Playback times and voltage samples must be finite")
        intervals = np.diff(t)
        dt = (t[-1] - t[0]) / (t.size - 1)
        if np.any(intervals <= 0) or not np.allclose(
            intervals,
            dt,
            rtol=1e-8,
            atol=1e-12,
        ):
            raise ValueError(
                "Playback times must be strictly increasing and uniformly spaced in seconds",
            )
        fs = 1.0 / float(dt)
        if not 0 < self.f_nom_hz < fs / 2:
            raise ValueError(
                "f_nom_hz must be positive and below half the CSV sampling rate",
            )
        self.state = ScenarioState(
            t=t.copy(),
            fs_hz=fs,
            f_nom_hz=self.f_nom_hz,
            seed=self.seed,
            f_true=np.full_like(t, np.nan),
            phi=np.full_like(t, np.nan),
            A=np.full_like(t, np.nan),
            roco_f_true=np.full_like(t, np.nan),
            v=voltage.copy()[:, None],
            schema={
                "scenario_id": self.scenario_id,
                "csv_path": self.csv_path,
                "sha256_lf": digest,
                "input_kind": kind,
                "reference_kind": "unavailable",
                "voltage_column": self.v_column_idx,
                "seed": self.seed,
                "fs_hz": fs,
                "f_nom_hz": self.f_nom_hz,
                "time_source": "CSV column 0 (s)",
            },
        )
        return ScenarioOutput(self.scenario_id, self.state)
