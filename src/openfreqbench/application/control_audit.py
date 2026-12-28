"""Contract 224-v1. Independent of the historical scores and their masks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from openfreqbench.application.panel_protocol import MODULES

FS = 10_000
EVENT = 2_000
COUNT = 4_001
ATOL_HZ = 1e-8
PROFILE = "224-v1"
# In review order. A candidate is a hypothesis, never a fallback.
CANDIDATES = {
    "ekf": "EKF_Freq",
    "ra_ekf": "RAEKF",
    "prony": "Prony",
    "zcd": "ZeroCrossing",
    "sogi_fll": "SOGI_FLL",
    "esprit": "ESPRIT",
    "ipdft": "IpDFT",
    "koopman": "Koopman_RKDPMU",
    "lkf2": "LKF",
    "pll": "SRF_PLL",
    "rls": "RLS",
    "sogi_pll": "SOGI_PLL",
    "tft": "TFT",
    "tkeo": "TKEO_DESA2",
    "ukf": "UKF",
    "type3_sogi_pll": None,
}
# Fixed cohort. New registrations require a new explicit inventory decision.
UNPAIRED = (
    "ANF",
    "Adaptive_EKF",
    "Baseline_Passthrough",
    "BiLSTM_Regressor",
    "CKF",
    "DDSRF_PLL",
    "DSOGI_FLL",
    "DynamicPhasor",
    "EPLL",
    "EchoState_Reservoir",
    "FFTPeak",
    "GRU_Regressor",
    "Goertzel",
    "Hilbert_IF",
    "IZC",
    "LSTM_Regressor",
    "MLP_Window",
    "MUSIC",
    "PI_GRU",
    "RDFT",
    "RLS_VFF",
    "TCN_Freq",
    "TemporalCNN",
    "Transformer_Freq",
    "WLS",
)
CASES = (
    "nominal",
    "off_nominal",
    "ramp_up",
    "ramp_down",
    "phase_step",
    "sag",
    "composite",
)
Array = NDArray[np.float64]
Mask = NDArray[np.bool_]


def check_inventory(names: list[str]) -> None:
    """Reject both collisions and unreviewed changes on either side."""
    cohort = [n for n in CANDIDATES.values() if n] + list(UNPAIRED)
    if (
        len(MODULES) != 16
        or set(MODULES) != set(CANDIDATES)
        or len(set(cohort)) != 40
        or len(cohort) != 40
        or sorted(cohort) != sorted(names)
    ):
        raise ValueError(
            "Registry or P03 inventory changed. Review 224-v1 before comparison.",
        )


def fixture(case: str) -> tuple[Array, Array]:
    """Return only time in seconds and single-phase peak voltage in pu."""
    if case not in CASES:
        raise ValueError(f"Unknown audit case {case}")
    t = np.arange(COUNT) / FS
    u = np.maximum(0.0, t - t[EVENT])
    f = 59.3 if case == "off_nominal" else 60.0
    phase = 2 * np.pi * f * t + 0.37
    if case in ("ramp_up", "ramp_down", "composite"):
        phase += np.pi * (2 if case == "ramp_up" else -2) * u**2
    if case in ("phase_step", "composite"):
        phase[EVENT:] += np.pi / 4
    voltage = np.cos(phase)
    if case in ("sag", "composite"):
        voltage[EVENT:] *= 0.75
    if case == "composite":
        voltage[EVENT:] += 0.15 * np.exp(-u[EVENT:] / 0.03)
        rng = np.random.Generator(np.random.PCG64(22401))
        voltage += rng.standard_normal(COUNT) * (0.01 / np.sqrt(2.0))
    return t, voltage


@dataclass(frozen=True)
class Trace:
    hz: Array
    valid: Mask | None = None

    def __post_init__(self) -> None:
        if (
            np.ma.isMaskedArray(self.hz)
            or self.hz.dtype.kind != "f"
            or self.hz.shape != (COUNT,)
        ):
            raise ValueError("Expected a full floating point output vector")
        if self.valid is not None and (
            np.ma.isMaskedArray(self.valid)
            or self.valid.dtype.kind != "b"
            or self.valid.shape != self.hz.shape
        ):
            raise ValueError("Invalid validity mask")


def unchanged(a: Trace, b: Trace, length: int) -> bool:
    """Test repeatability or prefix invariance within one implementation."""
    if not 0 < length <= COUNT or (a.valid is None) != (b.valid is None):
        raise ValueError("Incompatible prefixes")
    return bool(
        np.allclose(a.hz[:length], b.hz[:length], rtol=0, atol=ATOL_HZ, equal_nan=True)
        and np.isfinite(a.hz[:length]).any()
        and (
            a.valid is None
            or (
                b.valid is not None
                and np.array_equal(a.valid[:length], b.valid[:length])
            )
        ),
    )


def compare(p03: Trace, local: Trace) -> dict[str, Any]:
    """Contrast delivered frequencies at identical indices, retaining both masks."""
    if local.valid is None or p03.valid is not None:
        raise ValueError("Only the registry supplies validity")
    a, b = np.isfinite(p03.hz), np.isfinite(local.hz)
    joint = a & b
    mismatch = a ^ b
    valid = joint & local.valid
    post = valid & (np.arange(COUNT) >= EVENT)
    delta = np.zeros(COUNT)
    with np.errstate(over="raise"):
        np.subtract(local.hz, p03.hz, where=joint, out=delta)
    absolute = np.abs(delta)
    differences = np.flatnonzero(mismatch | (absolute > ATOL_HZ))
    start = int(differences[0]) if differences.size else None
    peak = int(np.argmax(np.where(joint, absolute, -1))) if joint.any() else None
    status = "match" if joint.any() else "unavailable"
    if differences.size:
        status = "different"
    if not post.any():
        status = "unavailable"
    return dict(
        result=status,
        p03_finite=int(a.sum()),
        registry_finite=int(b.sum()),
        finite_mismatches=int(mismatch.sum()),
        joint_finite=int(joint.sum()),
        numeric_differences=int((absolute > ATOL_HZ).sum()),
        post_differences=int(((absolute > ATOL_HZ) & post).sum()),
        registry_valid_finite=int((b & local.valid).sum()),
        joint_valid_post=int(post.sum()),
        first_difference=start,
        max_abs_hz=float(absolute[peak]) if peak is not None else None,
        peak_index=peak,
        peak_time_s=peak / FS if peak is not None else None,
        max_valid_post_hz=float(np.max(absolute[post])) if post.any() else None,
    )


def controls() -> None:
    """A finite mask change or a single-sample delay must invalidate agreement."""
    x = 60.0 + 2 * np.arange(COUNT) / FS
    valid = np.ones(COUNT, dtype=bool)
    if (
        compare(Trace(x), Trace(x.copy(), valid))["result"] != "match"
        or compare(Trace(x), Trace(np.roll(x, 1), valid))["result"] != "different"
    ):
        raise ValueError("Comparator control failed")
    masked = x.copy()
    masked[EVENT] = np.nan
    if compare(Trace(x), Trace(masked, valid))["finite_mismatches"] != 1:
        raise ValueError("Comparator mask control failed")
