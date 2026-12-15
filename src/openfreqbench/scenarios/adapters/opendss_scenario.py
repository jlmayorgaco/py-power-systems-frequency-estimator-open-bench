"""
openfreqbench/scenarios/adapters/opendss_scenario.py

Adapter to load OpenDSS CSV playback files into ScenarioBase representations.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import numpy as np

from openfreqbench.scenarios._base import ScenarioBase, ScenarioOutput, ScenarioState


@dataclass
class OpenDSSPlaybackScenario(ScenarioBase):
    """
    Reads OpenDSS exported CSV curves for algorithm playback testing.
    """

    csv_path: str = ""
    fs_hz: float = 10000.0
    v_column_idx: int = 1

    scenario_id: ClassVar[str] = "OpenDSS_Playback"

    def build(self) -> ScenarioOutput:
        if not self.csv_path:
            raise ValueError("csv_path must be provided.")

        data = np.genfromtxt(self.csv_path, delimiter=",", skip_header=1)
        v_data = data if data.ndim == 1 else data[:, self.v_column_idx]

        f_nom = 60.0
        n = len(v_data)
        nan_arr = np.full(n, float("nan"))

        state = ScenarioState(
            t=np.arange(n) / self.fs_hz,
            fs_hz=self.fs_hz,
            f_nom_hz=f_nom,
            # Real-world playback: ground truth is unavailable.
            # Truth arrays are NaN so metrics that require them propagate NaN
            # rather than crashing. Accuracy metrics are meaningless for this
            # scenario; only latency and stability metrics apply.
            seed=0,
            f_true=nan_arr.copy(),
            phi=nan_arr.copy(),
            A=nan_arr.copy(),
            roco_f_true=nan_arr.copy(),
            v=v_data.reshape(-1, 1),
            schema={"scenario_id": self.scenario_id, "csv_path": self.csv_path},
        )
        return ScenarioOutput(scenario_id=self.scenario_id, state=state)
