"""Offline independent integrator, explicit failure paths and optional real batch solve."""

import os
from pathlib import Path

import numpy as np
import pytest
from scipy.integrate import solve_ivp

from openfreqbench.adapters.ngspice import solve
from openfreqbench.application.ieee13_emt import (
    SOURCE,
    benchmark,
    compare_voltages,
    excursions,
)
from openfreqbench.scenarios.ieee13_emt import (
    FS,
    LOAD,
    OFF,
    OMEGA,
    ON,
    PHASE,
    SAG,
    STOP,
    L,
    R,
    analytic,
    netlist,
)


def test_integrate_line():
    t, expected = analytic()
    x = np.zeros(3)
    for a, b, scale in [(0.0, ON, 1.0), (ON, OFF, SAG), (OFF, STOP, 1.0)]:

        def rhs(time, current, level=scale):
            source = np.array([level, 1.0, 1.0]) * np.cos(OMEGA * time + PHASE)
            return np.linalg.solve(L, source - R @ current - LOAD * current)

        select = (t >= a) & (t <= b)
        solution = solve_ivp(
            rhs,
            (a, b),
            x,
            t_eval=t[select],
            rtol=1e-9,
            atol=1e-11,
            method="DOP853",
        )
        assert solution.success
        np.testing.assert_allclose(
            solution.y.T * LOAD,
            expected[select],
            atol=1e-8,
            rtol=0,
        )
        x = solution.y[:, -1]
    rows, _ = excursions(t, expected[:, 0])
    assert len(rows) == 3
    assert all(w["expected"] == FS // 10 for r in rows for w in r["windows"])
    assert all(w["valid"] > 0 for r in rows for w in r["windows"])


def test_reject_failed_refinement():
    _, v = analytic()
    compare_voltages(v, v + 1e-5, v + 1e-6)
    with pytest.raises(ValueError):
        compare_voltages(v, v + 1e-6, v + 1e-5)
    bad = v.copy()
    bad[0, 2] = 0.001
    with pytest.raises(ValueError):
        compare_voltages(v, v + 0.01, bad)
    with pytest.raises(ValueError):
        compare_voltages(v, v[:-1], v)


def test_no_implicit_fallback(tmp_path):
    with pytest.raises(FileNotFoundError):
        solve(tmp_path / "missing", 4, tmp_path)
    with pytest.raises(ValueError):
        netlist(0)
    assert all(
        k in netlist(4)
        for k in ("K01", "K12", "K02", "H10", "H12", "H21", "H20", "H01", "H02")
    )
    fixture = tmp_path / SOURCE
    fixture.parent.mkdir(parents=True)
    fixture.write_bytes(b"changed")
    with pytest.raises(ValueError, match="digest"):
        benchmark(tmp_path, tmp_path / "missing", tmp_path / "output")
    assert not (tmp_path / "output").exists()


@pytest.mark.skipif(
    not os.getenv("OFB_NGSPICE"),
    reason="Set OFB_NGSPICE to run the optional batch circuit",
)
def test_external_batch(tmp_path):
    binary = Path(os.environ["OFB_NGSPICE"])
    coarse, v = solve(binary, 4, tmp_path)
    fine, v2 = solve(binary, 8, tmp_path)
    assert v == v2
    compare_voltages(analytic()[1], coarse, fine)
