"""
openfreqbench/scenarios/adapters/comtrade_scenario.py

Adapter to parse COMTRADE files into canonical ScenarioBase representations.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import numpy as np

from openfreqbench.scenarios._base import ScenarioBase, ScenarioOutput, ScenarioState


@dataclass
class COMTRADEScenario(ScenarioBase):
    """
    Parses IEEE COMTRADE (.cfg / .dat) files as a benchmark scenario.
    """

    cfg_path: str = ""
    dat_path: str = ""
    channel_idx: int = 0

    scenario_id: ClassVar[str] = "COMTRADE_Playback"

    def build(self) -> ScenarioOutput:
        if not self.cfg_path or not self.dat_path:
            raise ValueError("cfg_path and dat_path must be specified.")

        try:
            import comtrade
        except ImportError as exc:
            raise ImportError(
                "Please install 'comtrade' (pip install comtrade) to use COMTRADEScenario.",
            ) from exc

        rec = comtrade.Comtrade()
        rec.load(self.cfg_path, self.dat_path)

        fs = rec.cfg.sample_rates[0][0]
        v_data = np.array(rec.analog[self.channel_idx], dtype=float)

        # Determine nominal manually if possible, or assume 60Hz
        f_nom = 60.0

        n = len(v_data)
        nan_arr = np.full(n, float("nan"))

        state = ScenarioState(
            t=np.arange(n) / fs,
            fs_hz=fs,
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
            schema={"scenario_id": self.scenario_id, "cfg_path": self.cfg_path},
        )
        return ScenarioOutput(scenario_id=self.scenario_id, state=state)
