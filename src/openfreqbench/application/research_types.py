"""Data at the boundary between observation, paired scoring and presentation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

Array = np.ndarray[Any, Any]
METHODS = ("Candidate", "ZeroCrossing", "EKF_Freq")
CASES = (
    "IBR_Fault_v1",
    "G1_E2_Gaussian_Noise",
    "G5_E20_SNR_Sweep",
    "G1_E2_Gaussian_Noise_Sweep",
    "G3_E13_Impulsive_Outliers",
)
PROFILE = "research-v1"
FS_HZ = 10000
NOMINAL_HZ = 60
EVENT_S = 0.5
SAMPLES = 2 * FS_HZ


@dataclass(frozen=True)
class Trial:
    """A phase-A observation and three predictions on its physical sample grid."""

    scenario: str
    seed: int
    signal_sha256: str
    time: Array
    voltage: Array
    reference: Array
    predictions: Array
    reasons: tuple[str | None, ...]
