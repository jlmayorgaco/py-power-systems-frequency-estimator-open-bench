"""Typed native adapter for the optional P03 batch benchmark."""

from __future__ import annotations

import ctypes as ct
from pathlib import Path

import numpy as np


class Native233:
    def __init__(self, path: Path):
        self.library = ct.CDLL(str(path.resolve()))
        abi = self.library.ofb_panel233_version
        abi.argtypes = []
        abi.restype = ct.c_int
        if abi() != 1:
            raise ValueError("Unsupported block kernel ABI")
        self.fn = self.library.ofb_panel233_run
        doubles = np.ctypeslib.ndpointer(
            dtype=np.float64,
            ndim=1,
            flags=("C_CONTIGUOUS", "ALIGNED"),
        )
        self.fn.argtypes = [
            ct.c_int,
            doubles,
            ct.c_int,
            doubles,
            ct.c_int,
            doubles,
            ct.c_int,
        ]
        self.fn.restype = ct.c_int

    def __call__(self, method, voltage, coefficients):
        if type(method) is not int or method not in (1, 2):
            raise ValueError("Bad kernel ID")
        arrays = []
        for a in (voltage, coefficients):
            if (
                not isinstance(a, np.ndarray)
                or a.ndim != 1
                or a.dtype != np.float64
                or np.ma.isMaskedArray(a)
                or a.size > 8001
            ):
                raise ValueError(
                    "Expected a real float64 vector with at most 8001 samples",
                )
            arrays.append(np.require(a, requirements=["C", "A"]))
        v, cfg = arrays
        out = np.empty(v.shape, dtype=np.float64)
        code = self.fn(method, v, len(v), cfg, len(cfg), out, len(v))
        if code:
            raise ValueError(f"Block kernel rejected data ({code})")
        return out
