"""Three-phase synthetic records defined by their sequence phasors.

Voltages are in per unit of the nominal phase-to-neutral peak. The reference is
the positive-sequence frequency, not the derivative of an individual phase.
The records are not in the scenario registry.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]
_A = complex(-0.5, 3**0.5 / 2)  # 120 degrees


@dataclass(frozen=True)
class SequenceEvent:
    """Fault phasors ``(V0, V1, V2)`` between onset and clearing.

    Outside the fault the record is balanced with ``V1 = 1``. With
    ``v2_decay_s`` the negative sequence decays exponentially after clearing.
    """

    fault: tuple[complex, complex, complex]
    v2_decay_s: float | None = None


@dataclass(frozen=True, eq=False)
class SequenceRecord:
    """Three simultaneous channels and the quantities known by construction.

    ``reference_hz`` is NaN where ``|V1|`` is below the declared threshold.
    ``phase_a_hz`` is the analytic derivative of the phase-a angle without the
    impulses at the events, for diagnosis only.
    """

    t: Array
    abc: Array
    phasors: NDArray[np.complex128]
    theta: Array
    reference_hz: Array
    phase_a_hz: Array


def polar(magnitude: float, degrees: float) -> complex:
    """Return a phasor from its magnitude and angle in degrees."""
    return complex(magnitude * np.exp(1j * np.deg2rad(degrees)))


def sequence_of(a: complex, b: complex, c: complex) -> tuple[complex, complex, complex]:
    """Return ``(V0, V1, V2)`` of three phase phasors in abc order."""
    return (
        (a + b + c) / 3,
        (a + _A * b + _A**2 * c) / 3,
        (a + _A**2 * b + _A * c) / 3,
    )


def synthesize(
    event: SequenceEvent,
    *,
    nominal_hz: float,
    ramp_hz_s: float = 0.0,
    clearing_angle: float = 0.0,
    order: str = "abc",
    undefined_below_pu: float = 0.05,
    fs_hz: float = 10_000.0,
    samples: int = 9000,
    onset_index: int = 3000,
    clearing_s: float = 0.3,
) -> SequenceRecord:
    """Build one clean record with the onset half a sample before ``onset_index``.

    ``clearing_angle`` is the carrier angle in radians at ``clearing_s``. The
    ramp starts at the onset. ``order="acb"`` exchanges channels b and c after
    the synthesis, so the phasors keep their meaning in the declared order.
    """
    if order not in ("abc", "acb"):
        raise ValueError(f"Unknown phase order {order!r}")
    t = np.asarray((np.arange(samples) - onset_index + 0.5) / fs_hz, dtype=float)
    u = np.maximum(t, 0)
    turns = nominal_hz * (t - clearing_s) + ramp_hz_s * (u**2 - clearing_s**2) / 2
    theta = clearing_angle + 2 * np.pi * turns
    carrier = nominal_hz + ramp_hz_s * u

    fault = (t > 0) & (t < clearing_s)
    phasors = np.zeros((samples, 3), dtype=complex)
    phasors[:, 1] = 1
    phasors[fault] = event.fault
    slope = np.zeros(samples, dtype=complex)  # d(V0 + V1 + V2)/dt
    if event.v2_decay_s is not None:
        after = t > clearing_s
        tail = event.fault[2] * np.exp(-(t[after] - clearing_s) / event.v2_decay_s)
        phasors[after, 2] = tail
        slope[after] = -tail / event.v2_decay_s

    v0, v1, v2 = phasors.T
    legs = (v0 + v1 + v2, v0 + _A**2 * v1 + _A * v2, v0 + _A * v1 + _A**2 * v2)
    spin = np.exp(1j * theta)
    abc = np.stack([(leg * spin).real for leg in legs], axis=1)
    if order == "acb":
        abc = abc[:, [0, 2, 1]]

    power = np.abs(legs[0]) ** 2
    turning = np.divide(
        (slope * np.conj(legs[0])).imag,
        power,
        out=np.full(samples, np.nan),
        where=power > 1e-24,
    )
    return SequenceRecord(
        t=t,
        abc=abc,
        phasors=phasors,
        theta=theta,
        reference_hz=np.where(np.abs(v1) < undefined_below_pu, np.nan, carrier),
        phase_a_hz=np.asarray(carrier + turning / (2 * np.pi)),
    )
