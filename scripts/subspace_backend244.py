"""Opt-in worker binding for the frozen P03 subspace experiment."""

from __future__ import annotations

from functools import partial
from pathlib import Path
from threading import local

import numpy as np
from scripts import panel_backend233, subspace244

from openfreqbench.application.panel_protocol import (
    MODULES,
    SETTINGS_HASH,
    file_sha,
    fingerprint,
)
from openfreqbench.runners import panel


class _Diagnostics(local):
    """A worker never writes counters in another thread or a preceding trial."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.counts = {
            name: [0] * len(subspace244.REASONS) for name in subspace244.SIZES
        }
        self.failures = []
        return {"counts": self.counts, "failures": self.failures}


_diagnostics = _Diagnostics()
HISTORICAL = {14: 7359, 47: 5839}


def identity(library):
    return {
        "name": "guarded-subspace-244-v1",
        "kernels": panel_backend233.identity(library),
        "sources": {
            Path(f).name: file_sha(Path(f)) for f in (__file__, subspace244.__file__)
        },
        "reasons": list(subspace244.REASONS),
    }


def original(name, window, h):
    from estimators.esprit import _esprit_core
    from estimators.koopman import _koopman_edmd_core
    from estimators.prony import _prony_svd_core

    if name == "prony":
        return _prony_svd_core(window, h, subspace244.DT, 166, 4)[0]
    if name == "esprit":
        return _esprit_core(window, h, subspace244.DT)
    if name != "koopman":
        raise ValueError("Unknown subspace method")
    try:
        return _koopman_edmd_core(window, subspace244.DT)
    except Exception:
        # The P03 Koopman caller holds on a failed decomposition.
        return np.nan


class Sliding:
    """Fixed P03 interface for the existing prefix scheduler.

    The scheduler copies the previous N-1 samples, absolute offset and held
    output. No future sample, case name, truth or archived output is consulted.
    """

    def __init__(self, name):
        self.name = name
        self.size = subspace244.SIZES[name]
        self.scratch = np.empty((self.size // 2, self.size - self.size // 2 + 1))
        self.reset()

    def reset(self):
        self.offset = 0
        self.history = np.zeros(self.size - 1)
        self.last = np.nan

    def estimate(self, t, v):
        if (
            t.shape != v.shape
            or len(t) < 2
            or t.dtype != np.float64
            or not np.allclose(np.diff(t), subspace244.DT, rtol=0, atol=1e-12)
        ):
            raise ValueError("Expected the frozen 10 kHz time grid")
        self.reset()
        return self.step_vectorized(v)

    def step_vectorized(self, v):
        if (
            np.ma.isMaskedArray(v)
            or v.ndim != 1
            or v.dtype != np.float64
            or not np.isfinite(v).all()
        ):
            raise ValueError("Expected finite float64 observations")
        values = np.concatenate((self.history, v))
        out = np.empty_like(v)
        n = self.size
        name = self.name
        counts = _diagnostics.counts[name]
        first = 0 if name == "koopman" else ((n + 9) // 10) * 10 - 1
        start = first - self.offset
        if start < 0:
            start %= 10
        out[:start] = self.last
        for j in range(start, len(v), 10):
            if name == "prony" or abs(v[j]) > (1e-4 if name == "esprit" else 1e-3):
                window = values[j : j + n]
                if self.offset + j + 1 < n:
                    val, reason = np.nan, 5
                else:
                    try:
                        val, reason = subspace244.solve(name, window, self.scratch)
                    except np.linalg.LinAlgError:
                        val, reason = np.nan, 2
                counts[reason] += 1
                if reason:
                    try:
                        val = original(name, window, self.scratch)
                    except Exception as exc:
                        _diagnostics.failures.append(
                            {
                                "method": name,
                                "index": self.offset + j,
                                "source": "P03",
                                "error": type(exc).__name__,
                            },
                        )
                        raise
                if name == "prony":
                    self.last = val if np.isfinite(val) else np.nan
                elif 40.0 < val < 80.0:
                    self.last = val
            out[j : j + 10] = self.last
        self.offset += len(v)
        self.history = values[-(n - 1) :].copy()
        return out


def initialize(folder, specs, library, expected):
    if identity(library) != expected or fingerprint(specs) != SETTINGS_HASH:
        raise ValueError("Changed subspace implementation or settings")
    panel_backend233.initialize(folder, specs, library, expected["kernels"])
    for name in subspace244.SIZES:
        panel._classes[MODULES.index(name)] = (partial(Sliding, name), {})


def validate_failures(case, block, failures):
    """Matching exception names alone do not identify the two #229 failures."""
    expected = []
    if case == "N03" and block in HISTORICAL:
        expected = [
            dict(
                method="esprit",
                index=HISTORICAL[block],
                source="P03",
                error="ValueError",
            ),
        ]
    if failures != expected:
        raise ValueError(f"Unverified failure provenance for {case}-{block:02}")


def execute_block(job):
    from scripts.prony_prefix275 import execute_block as grouped, write

    records = {}

    def reset_counts(case):
        records[case] = _diagnostics.reset()

    block, overhead, part = grouped(job, reset_counts)
    for case, record in records.items():
        validate_failures(case, block, record["failures"])
    destination = Path(job[0]).parent / f"updates-{block:02}.json"
    write(destination, records)
    return block, overhead, part
