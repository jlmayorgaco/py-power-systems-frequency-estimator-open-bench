"""Opt-in native block ABI. A stream owns its state and consumes one regular grid."""

from __future__ import annotations

import ctypes as ct
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

METHODS = {"ZeroCrossing": 1, "EKF_Freq": 2, "TKEOBackwardV1": 3}
MAX_BLOCK = 65536
STATE_BYTES = 256


class NativeStream:
    """Fixed 10 kHz, 60 Hz Q1 controls or the separately identified TKEO 252-v1."""

    def __init__(self, library: Path, name: str, origin: float = 0.0):
        if name not in METHODS:
            raise ValueError("Unknown native stream")
        self._lib = ct.CDLL(str(library.resolve(strict=True)))
        self._lib.ofb_stream_version.argtypes = []
        self._lib.ofb_stream_version.restype = ct.c_uint32
        if self._lib.ofb_stream_version() != 2:
            raise ValueError("Stream ABI 2 required")
        ptr, size = ct.c_void_p, ct.c_uint32
        self._lib.ofb_stream_init.argtypes = [ptr, size, size, ct.c_double]
        self._lib.ofb_stream_push.argtypes = [ptr, size, ptr, size, ptr, ptr, ptr, ptr]
        self._state = ct.create_string_buffer(STATE_BYTES)
        self._method = METHODS[name]
        self._origin = float(origin)
        self.reset()

    def reset(self) -> None:
        if self._lib.ofb_stream_init(
            self._state,
            STATE_BYTES,
            self._method,
            self._origin,
        ):
            raise ValueError("Invalid native stream initialization")

    def push(self, voltage: NDArray[np.float64]) -> tuple[
        NDArray[np.float64],
        NDArray[np.float64],
        NDArray[np.bool_],
        NDArray[np.uint8],
    ]:
        """Copy strided inputs if needed. Return time, Hz, validity and decision codes."""
        if (
            not isinstance(voltage, np.ndarray)
            or np.ma.isMaskedArray(voltage)
            or voltage.ndim != 1
            or voltage.dtype != np.float64
            or len(voltage) > MAX_BLOCK
        ):
            raise ValueError("Expected at most 65536 unmasked float64 samples")
        v = np.require(voltage, requirements=["C", "A"])
        hz, t = np.empty(len(v)), np.empty(len(v))
        valid = np.empty(len(v), dtype=bool)
        codes = np.empty(len(v), dtype=np.uint8)
        status = self._lib.ofb_stream_push(
            self._state,
            STATE_BYTES,
            v.ctypes.data,
            len(v),
            hz.ctypes.data,
            t.ctypes.data,
            valid.ctypes.data,
            codes.ctypes.data,
        )
        if status:
            raise ValueError(f"Native stream rejected block with status {status}")
        return t, hz, valid, codes
