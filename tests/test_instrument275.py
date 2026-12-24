import json

import numpy as np
import pytest
from scripts.instrument275 import counterexamples, instrument_backend
from scripts.prony275 import PronyWorkspace


def test_instrumentation_counts_backend_calls_and_hankel_writes():
    voltage = np.cos(2 * np.pi * 60 * np.arange(340) / 10000)
    result, stats = instrument_backend(
        PronyWorkspace(333, 166, 4, "svd"),
        voltage,
        1 / 10000,
    )
    assert result.shape == (340,)
    assert stats["update_count"] == 1
    assert stats["linalg"]["svd"]["calls"] == 1
    assert stats["linalg"]["lstsq"]["calls"] == 1
    assert stats["linalg"]["eigvals"]["calls"] == 1
    assert stats["hankel_write_calls"] == 1
    assert stats["hankel_logical_write_bytes"] == 166 * 168 * 8
    assert stats["hankel_fill_calibration"]["loops"] == 1
    assert stats["allocations_by_shape"]["340"]["calls"] == 1


def test_scipy_backend_instruments_its_own_factorization():
    voltage = np.cos(2 * np.pi * 60 * np.arange(340) / 10000)
    _, stats = instrument_backend(
        PronyWorkspace(333, 166, 4, "scipy-svd"),
        voltage,
        1 / 10000,
    )
    assert stats["linalg"]["svd"]["calls"] == 1
    assert stats["linalg"]["lstsq"]["calls"] == 1
    assert stats["linalg"]["eigvals"]["calls"] == 1


def test_gram_rank_fallback_counts_the_svd_call():
    voltage = np.zeros(340)
    voltage[-1] = 1.0
    _, stats = instrument_backend(
        PronyWorkspace(333, 166, 4, "gram-eigh"),
        voltage,
        1 / 10000,
    )
    assert stats["linalg"]["eigh"]["calls"] == 1
    assert stats["linalg"]["svd"]["calls"] == 1


def test_counterexamples_archive_missing_outputs_and_energy_control():
    def oracle(frame, buffer, dt, rows, order):
        assert frame.shape == (333,) and buffer.shape == (166, 168)
        assert (dt, rows, order) == (1e-4, 166, 4)
        return 60.0, 1.0

    evidence = counterexamples(oracle)
    assert all(row["backends"]["p03"]["radius"] == 1.0 for row in evidence["cases"])
    json.dumps(evidence, allow_nan=False)
    names = {row["case"] for row in evidence["cases"]}
    assert "mixture_60_83_hz" in names
    assert "gram_underflow_1e-190" in names
    selector = next(
        row for row in evidence["cases"] if row["case"].startswith("sag_radius")
    )
    assert selector["radius_hz"] == pytest.approx(110.723873, abs=1e-6)
    assert selector["energy_hz"] == pytest.approx(59.953446, abs=1e-6)
