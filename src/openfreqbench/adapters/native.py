"""Opt-in C++ kernels for two well-defined Q1 configurations on a regular grid."""

from __future__ import annotations

import ctypes as ct
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from openfreqbench.application.paired import BlockMethod
from openfreqbench.estimators.monophasic.f1_kalman.ekf_freq import EKFFreqEstimator
from openfreqbench.estimators.monophasic.f3_recursive.zero_crossing import (
    ZeroCrossingEstimator,
)
from openfreqbench.estimators.registry import EstimatorRegistry

_INPUT = np.ctypeslib.ndpointer(
    dtype=np.float64,
    ndim=1,
    flags=("C_CONTIGUOUS", "ALIGNED"),
)
_OUTPUT = np.ctypeslib.ndpointer(
    dtype=np.float64,
    ndim=1,
    flags=("C_CONTIGUOUS", "ALIGNED", "WRITEABLE"),
)
_MASK = np.ctypeslib.ndpointer(
    dtype=np.uint8,
    ndim=1,
    flags=("C_CONTIGUOUS", "ALIGNED", "WRITEABLE"),
)
_ARGS = (_INPUT, ct.c_size_t, ct.c_double, _OUTPUT, _MASK)


class NativeBackend:
    """Load an explicitly selected, trusted local library. No implicit fallback."""

    def __init__(self, library: Path) -> None:
        self.path = Path(library).resolve(strict=True)
        self._lib = ct.CDLL(str(self.path))
        self._lib.ofb_abi_version.argtypes = []
        self._lib.ofb_abi_version.restype = ct.c_int
        if self._lib.ofb_abi_version() != 1:
            raise ValueError("Incompatible OpenFreqBench kernel ABI")
        self._lib.ofb_zero_crossing_v1.argtypes = [*_ARGS, ct.c_size_t, ct.c_int]
        self._lib.ofb_zero_crossing_v1.restype = ct.c_int
        self._lib.ofb_ekf_v1.argtypes = [*_ARGS, ct.c_double, ct.c_double]
        self._lib.ofb_ekf_v1.restype = ct.c_int

    def __call__(self, name: str) -> BlockMethod:
        cls = EstimatorRegistry.get(name)
        params = cls.default_config()
        extra: tuple[int, int] | tuple[float, float]
        if cls is ZeroCrossingEstimator and set(params) == {"fs", "filter_win"}:
            kernel = self._lib.ofb_zero_crossing_v1
            window = int(params["filter_win"])
            if window < 1:
                raise ValueError("filter_win must be positive")
            # Match sum(deque[float]) on the current Python runtime.
            extra = (window, int(sum([1e16, 1.0, -1e16]) == 1.0))
        elif cls is EKFFreqEstimator and set(params) == {"fs", "q_omega", "r"}:
            kernel = self._lib.ofb_ekf_v1
            extra = (float(params["q_omega"]), float(params["r"]))
        else:
            raise ValueError(f"Unsupported C++ method or configuration: {name}")
        if (cls.NOMINAL_FREQ_HZ, cls.MIN_VALID_FREQ_HZ, cls.MAX_VALID_FREQ_HZ) != (
            60,
            40,
            80,
        ):
            raise ValueError(f"{name}: incompatible Q1 frequency limits")

        def compute(
            voltage: NDArray[np.float64],
            fs_hz: float,
            nominal_hz: float,
        ) -> tuple[NDArray[np.float64], NDArray[np.bool_]]:
            if nominal_hz != 60.0:
                raise ValueError(
                    "The Q1 native kernels require a nominal frequency of 60 Hz",
                )
            data = np.require(voltage, dtype=np.float64, requirements=["C", "A"])
            if data.ndim != 1 or not data.size or not np.isfinite(data).all():
                raise ValueError("Expected a finite 1D voltage array")
            values = np.empty(data.size, dtype=np.float64)
            flags = np.empty(data.size, dtype=np.uint8)
            code = kernel(data, data.size, fs_hz, values, flags, *extra)
            if code:
                raise ValueError(f"{name}: kernel rejected input (code {code})")
            return values, flags.astype(bool)

        return BlockMethod(name, "cpp-block-v1", compute)
