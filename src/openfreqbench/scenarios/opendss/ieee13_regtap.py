"""Optional OpenDSS snapshot adapter for a user-supplied IEEE 13 feeder."""

from __future__ import annotations

from collections.abc import Callable
import math
from pathlib import Path
import re
from typing import Any

import numpy as np
from numpy.typing import NDArray
import pandas as pd

_IDENTIFIER = re.compile(r"^[A-Za-z0-9_.-]+$")


def _validate_inputs(
    master_file: Path,
    transformer_name: str,
    bus_name: str,
    tap_before: float,
    tap_after: float,
) -> Path:
    path = Path(master_file).expanduser().resolve()
    if not path.is_file() or path.suffix.lower() != ".dss":
        raise ValueError(
            "master_file must be an existing .dss file supplied by the caller",
        )
    if any(char in str(path) for char in "[]\r\n"):
        raise ValueError("master_file path cannot contain DSS command delimiters")
    if not _IDENTIFIER.fullmatch(transformer_name) or not _IDENTIFIER.fullmatch(
        bus_name,
    ):
        raise ValueError("transformer_name and bus_name must be simple DSS identifiers")
    if any(not math.isfinite(value) or value <= 0 for value in (tap_before, tap_after)):
        raise ValueError("tap values must be finite and positive")
    return path


def _snapshot(
    context: Any,
    master_file: Path,
    transformer_name: str,
    bus_name: str,
    tap: float,
    winding: int,
) -> tuple[list[tuple[int, float, float]], float]:
    context.AllowChangeDir = False
    context.AllowForms = False
    context.AllowEditor = False
    context.Text.Command = f"compile [{master_file}]"
    context.Text.Command = "set controlmode=off"
    context.Text.Command = (
        f"edit transformer.{transformer_name} wdg={winding} tap={tap:.12g}"
    )
    context.ActiveCircuit.Solution.Solve()
    if not context.ActiveCircuit.Solution.Converged:
        raise RuntimeError(f"OpenDSS failed to converge for tap {tap:g}")
    transformer = context.ActiveCircuit.Transformers
    transformer.Name = transformer_name
    transformer.Wdg = winding
    effective_tap = float(transformer.Tap)
    if not math.isclose(effective_tap, tap, rel_tol=0.0, abs_tol=1e-9):
        raise RuntimeError(
            f"Requested tap {tap:g} was not applied; OpenDSS reports {effective_tap:g}",
        )
    if context.ActiveCircuit.SetActiveBus(bus_name) < 0:
        raise ValueError(f"Bus {bus_name!r} was not found in the supplied feeder")
    values = context.ActiveCircuit.ActiveBus.puVmagAngle
    if len(values) == 0 or len(values) % 2:
        raise RuntimeError("OpenDSS returned no complete bus phasors")
    nodes = context.ActiveCircuit.ActiveBus.Nodes
    if len(nodes) * 2 != len(values):
        raise RuntimeError("Bus nodes and phasors have inconsistent lengths")
    pairs: list[tuple[int, float, float]] = []
    for index in range(0, len(values), 2):
        magnitude = float(values[index])
        angle_deg = float(values[index + 1])
        if not math.isfinite(magnitude) or not math.isfinite(angle_deg):
            raise RuntimeError("OpenDSS returned non-finite bus phasors")
        pairs.append((int(nodes[index // 2]), magnitude, angle_deg))
    return pairs, effective_tap


def run_ieee13_regtap(
    master_file: Path,
    transformer_name: str,
    bus_name: str,
    tap_before: float,
    tap_after: float,
    *,
    winding: int = 2,
    context_factory: Callable[[], Any] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Solve pre/post steady-state snapshots from a feeder supplied by the caller.

    Returns ``(signal, truth_df)``. ``signal`` contains per-phase bus voltage
    magnitude (pu) and angle (degrees) for the two independent snapshots.
    ``truth_df`` identifies the ordered tap states and labels their expected
    quasi-static comparison. It deliberately has no event timestamp, frequency
    trajectory, or RoCoF: steady-state power flow does not model those quantities.

    DSS-Python is an optional dependency and is imported only when this API is
    called. No feeder circuit is bundled or redistributed by OpenFreqBench.
    ``context_factory`` is a test seam; callers should normally omit it.
    """
    path = _validate_inputs(
        master_file,
        transformer_name,
        bus_name,
        tap_before,
        tap_after,
    )
    if isinstance(winding, bool) or not isinstance(winding, int) or winding < 1:
        raise ValueError("winding must be a positive integer")
    if context_factory is None:
        try:
            from dss import DSS
        except ImportError as exc:
            raise RuntimeError(
                "Install the 'opendss' extra to run this adapter",
            ) from exc
        context_factory = DSS.NewContext

    signal_rows: list[dict[str, object]] = []
    truth_rows: list[dict[str, object]] = []
    for order, (state, tap) in enumerate(
        (("pre", tap_before), ("post", tap_after)),
    ):
        pairs, effective_tap = _snapshot(
            context_factory(),
            path,
            transformer_name,
            bus_name,
            tap,
            winding,
        )
        for phase, magnitude, angle_deg in pairs:
            signal_rows.append(
                {
                    "state": state,
                    "bus": bus_name,
                    "phase": phase,
                    "voltage_pu": magnitude,
                    "angle_deg": angle_deg,
                },
            )
        truth_rows.append(
            {
                "event_order": order,
                "state": state,
                "tap_ratio": tap,
                "tap_ratio_effective": effective_tap,
                "expected_effect": "quasi_static_phasor_snapshot",
            },
        )
    return pd.DataFrame(signal_rows), pd.DataFrame(truth_rows)


def replay_tap(
    snapshots: pd.DataFrame,
    *,
    phase: int = 1,
    event_s: float = 0.5,
    duration_s: float = 1.0,
    fs_hz: float = 10000,
    nominal_hz: float = 60,
) -> tuple[NDArray[np.float64], pd.DataFrame]:
    """Synthesize a sinusoid from two solved RMS phasors with an assigned switch time.

    This is a stimulus for phase-step tests. The feeder did not simulate
    a time-domain transient or an instantaneous frequency trajectory.
    """
    if not all(
        math.isfinite(x) for x in (event_s, duration_s, fs_hz, nominal_hz)
    ) or not (0 < event_s < duration_s and 0 < nominal_hz < fs_hz / 2):
        raise ValueError("Invalid event, duration, sampling or nominal frequency")
    rows = snapshots[snapshots.phase == phase].set_index("state")
    if sorted(rows.index) != ["post", "pre"] or rows.bus.nunique() != 1:
        raise ValueError("Expected two matched bus states for the requested phase")
    t = np.arange(round(fs_hz * duration_s)) / fs_hz
    switch = int(np.searchsorted(t, event_s))
    if switch < 1 or switch >= len(t):
        raise ValueError("Both states must contain samples")
    select = t >= event_s

    def component(key: str) -> NDArray[np.float64]:
        return np.asarray(
            np.where(select, float(rows.at["post", key]), float(rows.at["pre", key])),
            dtype=np.float64,
        )

    amplitude = component("voltage_pu")
    offset = np.deg2rad(component("angle_deg"))
    if (
        np.any(~np.isfinite(amplitude))
        or np.any(amplitude < 0)
        or np.any(~np.isfinite(offset))
    ):
        raise ValueError("Invalid solved phasor")
    signal = np.sqrt(2) * amplitude * np.cos(2 * np.pi * nominal_hz * t + offset)
    event = np.arange(len(t)) == switch
    truth = pd.DataFrame(
        {
            "time_s": t,
            "event": event,
            "assigned_event_s": event_s,
            "state": np.where(select, "post", "pre"),
            "rms_pu": amplitude,
            "phase_offset_rad": offset,
            "f_true_hz": np.where(event, np.nan, nominal_hz),
            "rocof_true_hz_s": np.where(event, np.nan, 0.0),
            "source": "synthetic_phasor_step",
        },
    )
    return np.asarray(signal, dtype=np.float64), truth
