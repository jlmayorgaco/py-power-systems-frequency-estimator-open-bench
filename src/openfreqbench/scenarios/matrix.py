"""Representative registry cases with aligned observations and references."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np

from openfreqbench.scenarios._base import ScenarioOutput
from openfreqbench.scenarios.common.timebase import check_seed
from openfreqbench.scenarios.g4.e18_chamorro_event import (
    ChamorroFaultScenario,
    PlaybackKind,
)
from openfreqbench.scenarios.registry import ScenarioRegistry

_SWEEPS = {
    "G1_E2_Gaussian_Noise_Sweep": {"noise_sigma_start": 0.0, "noise_sigma_end": 0.2},
    "G5_E19_Phase_Jump_Sweep": {"sweep_value": math.pi / 4},
    "G5_E20_SNR_Sweep": {"sweep_value": 0.05},
}


def build_case(
    name: str,
    seed: int,
    playback: Path | None = None,
    *,
    playback_kind: PlaybackKind | None = None,
) -> ScenarioOutput:
    """Build a full-length case for evaluation, without tuning.

    Parameters
    ----------
    name : str
        Registered scenario ID. Sweeps select a single canonical realization.
    seed : int
        Common trial seed for the voltage generators.
    playback : Path, optional
        Chamorro CSV with time in seconds and phase A in the first two columns.
        Defaults to the legacy file relative to the working directory.
    playback_kind : str, optional
        Provenance declaration for a replacement CSV. The archived simulation
        is recognized by content. An unidentified file defaults to unknown.

    Returns
    -------
    ScenarioOutput
        One voltage column at times t in seconds. f_true in Hz uses those
        same times. Playback has an all-false reference_valid mask. Only the
        samples, timing and nominal frequency go to the estimator.
    """
    check_seed(seed)
    is_replay = name == ChamorroFaultScenario.scenario_id
    params: dict[str, Any] = {"seed": int(seed), **_SWEEPS.get(name, {})}
    if is_replay:
        if playback is not None:
            params["csv_path"] = str(playback)
        params["playback_kind"] = playback_kind
    output = ScenarioRegistry.build(name, params).build()
    state = output.state
    n = state.t.size
    if state.t.shape != (n,) or n < 2 or state.v.shape not in ((n, 1), (n, 3)):
        raise ValueError(
            f"{name} requires aligned timestamps and one or three voltage columns",
        )
    channels = state.v.shape[1]
    if channels == 3:
        state.v = state.v[:, :1].copy()
    if not output.sample_valid.all() or not 0 < state.f_nom_hz < state.fs_hz / 2:
        raise ValueError(
            f"{name} has invalid observations, sampling rate or nominal frequency",
        )
    if not np.allclose(np.diff(state.t), 1 / state.fs_hz, rtol=1e-8, atol=1e-12):
        raise ValueError(f"{name} timestamps must match the declared sampling rate")
    for values in (state.f_true, state.phi, state.A, state.roco_f_true):
        if values is None or values.shape != (n,):
            raise ValueError(f"{name} requires sample-aligned reference arrays")
        if is_replay and not np.isnan(values).all():
            raise ValueError(f"{name} has no independent reference")
        if not is_replay and not np.isfinite(values).all():
            raise ValueError(f"{name} must have finite synthetic references")
    schema = state.schema
    schema.pop("csv_path", None)
    schema.update(
        scenario_id=name,
        seed=int(seed),
        fs_hz=state.fs_hz,
        f_nom_hz=state.f_nom_hz,
        sample_count=n,
        duration_s=float(state.t[-1] - state.t[0]) if is_replay else n / state.fs_hz,
        input_kind=schema.get("input_kind", "synthetic"),
        reference_kind="unavailable" if is_replay else "analytic",
        reference_version=None if is_replay else "0.4.0",
        voltage_unit="source" if is_replay else "pu",
        observation="phase_a" if channels == 3 or is_replay else "single_phase",
        time_unit="s",
        frequency_unit="Hz",
    )
    schema.setdefault("event_times_s", [])
    return ScenarioOutput(name, state)
