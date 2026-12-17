"""An IEEE 13-node line reduction. Only the series line data come from the feeder."""

from __future__ import annotations

from itertools import combinations
from typing import Any

import numpy as np
from scipy.linalg import eigh

Array = np.ndarray[Any, Any]

SOURCE_SHA256 = "033ccd4005c6538e9de5b2218e83001802ce14fbc5b6c312896ae8cbc5d4a504"
FS = 9600
F0 = 60
OMEGA = 2 * np.pi * F0
PHASE = np.array([0.0, -2 * np.pi / 3, 2 * np.pi / 3])
# Pinned Line.650632, RG60 to 632, code mtx601 in ohm/mile at 60 Hz.
MILES = 2000 / 5280
R = MILES * np.array(
    [[0.3465, 0.1560, 0.1580], [0.1560, 0.3375, 0.1535], [0.1580, 0.1535, 0.3414]],
)
L = (MILES / OMEGA) * np.array(
    [[1.0179, 0.5017, 0.4236], [0.5017, 1.0478, 0.3849], [0.4236, 0.3849, 1.0348]],
)
# Laboratory terminations and sag are scenario choices. Peak source voltage is the base.
LOAD = np.array([4.0, 6.0, 5.0])
ON, OFF, STOP = 0.2, 0.3, 0.5
SAG = 0.65


def analytic() -> tuple[Array, Array]:
    """Solve L di/dt + (R + D)i = v by modal decomposition, with i(0)=0."""
    t = np.arange(round(STOP * FS) + 1) / FS
    rates, modes = eigh(R + np.diag(LOAD), L)
    output = np.empty((len(t), 3))
    current = np.zeros(3)
    for first, last, gain in [(0.0, ON, 1.0), (ON, OFF, SAG), (OFF, STOP, 1.0)]:
        a, b = round(first * FS), round(last * FS)
        u = np.exp(1j * PHASE) * np.array([gain, 1.0, 1.0])
        phasor = np.linalg.solve(R + np.diag(LOAD) + 1j * OMEGA * L, u)
        times = t[a : b + 1, None]
        steady = np.real(np.exp(1j * OMEGA * times) * phasor)
        initial = modes.T @ L @ (current - steady[0])
        transient = (np.exp(-(times - first) * rates) * initial) @ modes.T
        response = steady + transient
        output[a : b + 1] = response * LOAD
        current = response[-1]
    return t, output


def netlist(substeps: int) -> str:
    """Generate a fixed, self-contained ngspice circuit. No arbitrary deck is read."""
    if substeps not in (4, 8):
        raise ValueError("Use four or eight internal steps per output interval")
    dt = 1 / (FS * substeps)
    lines = [
        "OFB Line.650632 three-phase series RL with resistive test loads",
        ".options method=trap maxord=2 reltol=1e-8 abstol=1e-13 vntol=1e-11",
        f"Vgate gate 0 PWL(0 1 {ON-1e-9} 1 {ON} {SAG} {OFF-1e-9} {SAG} {OFF} 1)",
    ]
    for i in range(3):
        gain = "v(gate)*" if i == 0 else ""
        lines.extend(
            [
                f"B{i} src{i} 0 v={gain}cos({OMEGA:.16g}*time+({PHASE[i]:.16g}))",
                f"Vs{i} src{i} n{i}0 0",
                f"R{i} n{i}0 n{i}1 {R[i,i]:.16g}",
            ],
        )
        # Current-controlled voltage sources implement the off-diagonal losses.
        for k, j in enumerate([j for j in range(3) if i != j], 1):
            lines.append(f"H{i}{j} n{i}{k} n{i}{k+1} Vs{j} {R[i,j]:.16g}")
        lines.extend(
            [
                f"L{i} n{i}3 out{i} {L[i,i]:.16g} ic=0",
                f"Rload{i} out{i} 0 {LOAD[i]:.16g}",
            ],
        )
    for i, j in combinations(range(3), 2):
        coupling = L[i, j] / np.sqrt(L[i, i] * L[j, j])
        lines.append(f"K{i}{j} L{i} L{j} {coupling:.16g}")
    lines.extend(
        [
            ".control",
            "set numdgt=15",
            "set wr_singlescale",
            f"tran {dt:.16g} {STOP} 0 {dt:.16g} uic",
            "wrdata output.dat v(out0) v(out1) v(out2)",
            "quit",
            ".endc",
            ".end",
            "",
        ],
    )
    return "\n".join(lines)
