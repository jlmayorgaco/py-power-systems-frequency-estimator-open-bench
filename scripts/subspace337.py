"""Opt-in C++ P03 backend. The standalone library has no Python dependencies.

The historical replay alone rechecks weakly excited subspace updates
with the pinned SVD. Degenerate singular spaces have no unique rank-four cut.
"""

from __future__ import annotations

import ctypes as ct
from functools import partial
from pathlib import Path

import numpy as np
from scripts import panel_backend233, subspace_backend244 as control

from openfreqbench.application.panel_protocol import (
    MODULES,
    SETTINGS_HASH,
    file_sha,
    fingerprint,
)
from openfreqbench.runners import panel

NAMES = ("prony", "koopman", "esprit")
REASONS = ("regular", "refined_or_dense", "weak_p03", "ambiguous_p03")


def identity(library, solver):
    return {
        "name": "portable-subspace-337-v1",
        "kernels": panel_backend233.identity(library),
        "solver_sha256": file_sha(Path(solver)),
        "sources": {
            Path(p).name: file_sha(Path(p))
            for p in (__file__, control.__file__, control.subspace244.__file__)
        },
        "reasons": list(REASONS),
    }


class Native:
    """Call the same versioned, stateless chunk ABI used in the browser."""

    def __init__(self, path):
        lib = ct.CDLL(str(Path(path).resolve(strict=True)))
        if lib.ofb_subspace_version() != 1:
            raise ValueError("Unexpected subspace ABI")
        self.fn = lib.ofb_subspace_run
        self.fn.argtypes = [
            ct.c_uint,
            ct.c_void_p,
            ct.c_uint,
            ct.c_uint,
            ct.c_double,
            ct.c_void_p,
            ct.c_uint,
            ct.c_void_p,
        ]
        self.fn.restype = ct.c_int

    def __deepcopy__(self, memo):
        # The function has no mutable shared history.
        return self

    def chunk(self, name, values, offset, last):
        n = control.subspace244.SIZES[name]
        count = len(values) - n + 1
        if (
            np.ma.isMaskedArray(values)
            or values.ndim != 1
            or values.dtype != np.float64
            or not values.flags.c_contiguous
            or not 0 <= offset < 8001
            or not 0 < count <= 8001 - offset
        ):
            raise ValueError("Invalid subspace chunk")
        output = np.empty(count)
        flags = np.empty(count, dtype=np.uint8)
        code = self.fn(
            NAMES.index(name),
            values.ctypes.data,
            len(values),
            offset,
            last,
            output.ctypes.data,
            count,
            flags.ctypes.data,
        )
        if code or np.any(flags > len(REASONS)) or np.isinf(output).any():
            raise ValueError(f"Rejected subspace input or output ({code})")
        return output, flags


class Replay(control.Sliding):
    """Preserve control exceptions and record the exact cost of P03 rechecks."""

    def __init__(self, name, native):
        super().__init__(name)
        self.native = native

    def step_vectorized(self, v):
        if np.ma.isMaskedArray(v) or v.ndim != 1 or v.dtype != np.float64:
            raise ValueError("Expected float64 observations")
        values = np.concatenate((self.history, v))
        out, flags = self.native.chunk(self.name, values, self.offset, self.last)
        stats = control._diagnostics
        idx = np.flatnonzero(flags)
        counts = stats.counts[self.name]
        if self.name == "koopman":
            # A failed P03 DMD solve holds the last output. Distinguish
            # sparse excitation from the artificial startup zero padding.
            for j in np.flatnonzero(flags == 2):
                first = max(j, self.size - 1 - self.offset)
                observed = values[first : j + self.size]
                if len(observed) >= 5 and control.subspace244.weak_excitation(observed):
                    flags[j] = 3
        # Native execution is speculative. Record the full work separately
        # from logical attempts through the first historical exception.
        if getattr(stats, "native_counts", None) is not None:
            stats.native_counts[self.name] += len(idx)
        if np.any(flags >= 3):
            for k, j in enumerate(idx):
                code = int(flags[j])
                counts[code - 1] += 1
                if code >= 3:
                    try:
                        val = control.original(
                            self.name,
                            values[j : j + self.size],
                            self.scratch,
                        )
                    except Exception as exc:
                        stats.failures.append(
                            dict(
                                method=self.name,
                                index=int(self.offset + j),
                                source="P03",
                                error=type(exc).__name__,
                            ),
                        )
                        raise
                    if self.name == "prony" or 40.0 < val < 80.0:
                        self.last = val
                elif self.name != "prony":
                    # A previous recheck can change the held value. Retry
                    # with that value so a rejected update cannot restore
                    # the uncorrected hold from the speculative batch.
                    corrected, _ = self.native.chunk(
                        self.name,
                        values[j : j + self.size],
                        int(self.offset + j),
                        self.last,
                    )
                    self.last = corrected[0]
                    if getattr(stats, "native_counts", None) is not None:
                        stats.native_counts[self.name] += 1
                else:
                    self.last = out[j]
                end = idx[k + 1] if k + 1 < len(idx) else len(out)
                out[j:end] = self.last
        else:
            totals = np.bincount(flags, minlength=5)
            for i in range(4):
                counts[i] += int(totals[i + 1])
        self.last = out[-1]
        self.offset += len(v)
        self.history = values[-(self.size - 1) :].copy()
        return out


def initialize(folder, specs, library, expected, solver):
    if identity(library, solver) != expected or fingerprint(specs) != SETTINGS_HASH:
        raise ValueError("Changed portable solver or P03 settings")
    panel_backend233.initialize(folder, specs, library, expected["kernels"])
    native = Native(solver)
    for name in NAMES:
        panel._classes[MODULES.index(name)] = (partial(Replay, name, native), {})


def execute_block(job):
    from scripts.prony_prefix275 import execute_block as grouped, write

    records = {}

    def reset_counts(case):
        snapshot = control._diagnostics.reset()
        for name in NAMES:
            snapshot["counts"][name] = [0] * len(REASONS)
        snapshot["native_counts"] = dict.fromkeys(NAMES, 0)
        control._diagnostics.native_counts = snapshot["native_counts"]
        records[case] = snapshot

    block, overhead, part = grouped(job, reset_counts)
    for case, record in records.items():
        control.validate_failures(case, block, record["failures"])
    write(Path(job[0]).parent / f"updates-{block:02}.json", records)
    return block, overhead, part
