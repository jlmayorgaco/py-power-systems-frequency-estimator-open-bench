"""Regression controls for the diagnostic crosswalk, independent of the P03 checkout."""

import ast
import inspect
import json

import numpy as np
import pytest

from openfreqbench.application.control_audit import (
    ATOL_HZ,
    CANDIDATES,
    CASES,
    COUNT,
    EVENT,
    FS,
    Trace,
    check_inventory,
    compare,
    controls,
    fixture,
    unchanged,
)
from openfreqbench.estimators import registry
from openfreqbench.runners import control_audit as runner


def test_registration_calls_are_unique_before_the_dictionary_overwrites_them():
    module = ast.parse(inspect.getsource(registry))
    registrations = [
        getattr(registry, node.args[0].id).SPEC.name
        for node in ast.walk(module)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "register"
        and isinstance(node.args[0], ast.Name)
    ]
    check_inventory(registrations)
    for changed in (
        registrations[:-1],
        [*registrations, "new"],
        registrations[:-1] + registrations[:1],
    ):
        with pytest.raises(ValueError, match="inventory"):
            check_inventory(changed)


def test_inventory_separates_models_and_unassigned_controls():
    items = runner.inventory()
    assert len(items) == 40 and len(CANDIDATES) == 16
    assert CANDIDATES["type3_sogi_pll"] is None
    assert CANDIDATES["lkf2"] == "LKF"
    assert items["PI_GRU"]["model"]["independent_split"] == "unknown"
    assert items["GRU_Regressor"]["model"]["training"]["optimizer"] == "ridge"
    assert all(len(row["source_sha256"]) == 64 for row in items.values())
    json.dumps(items, allow_nan=False)


def test_audit_fixtures_have_the_specified_phases_and_clocks():
    t, base = fixture("nominal")
    np.testing.assert_array_equal(t, np.arange(4001) / 10000)
    for case in ("phase_step", "sag", "ramp_up", "ramp_down"):
        _, v = fixture(case)
        np.testing.assert_array_equal(v[:EVENT], base[:EVENT])
        assert not np.array_equal(v[EVENT:], base[EVENT:])
    assert fixture("sag")[1][EVENT] == pytest.approx(0.75 * base[EVENT])
    assert fixture("phase_step")[1][EVENT] == pytest.approx(np.cos(0.37 + np.pi / 4))
    for case, sign in (("ramp_up", 1), ("ramp_down", -1)):
        assert fixture(case)[1][-1] == pytest.approx(
            np.cos(0.37 + sign * 2 * np.pi * 0.2**2),
        )
    np.testing.assert_array_equal(fixture("composite")[1], fixture("composite")[1])
    assert len({fixture(c)[1].tobytes() for c in CASES}) == 7
    with pytest.raises(ValueError):
        fixture("unknown")


def test_identical_and_shifted_controls_and_absolute_tolerance():
    controls()
    x = np.full(COUNT, 60.0)
    y = x.copy()
    ok = np.ones(COUNT, dtype=bool)
    y[EVENT] += ATOL_HZ / 2
    assert compare(Trace(x), Trace(y, ok))["result"] == "match"
    y[EVENT] += 2 * ATOL_HZ
    assert compare(Trace(x), Trace(y, ok))["first_difference"] == EVENT
    assert unchanged(Trace(x), Trace(y), EVENT)
    assert not unchanged(Trace(x), Trace(y), COUNT)
    altered = ok.copy()
    altered[12] = False
    assert not unchanged(Trace(x, ok), Trace(x, altered), EVENT)
    with pytest.raises(ValueError):
        Trace(x[1:])
    with pytest.raises(ValueError):
        Trace(np.ma.masked_array(x))
    with pytest.raises(ValueError):
        Trace(x, np.ones(COUNT))


def test_startup_and_missing_values_have_separate_denominators():
    x = np.full(COUNT, 60.0)
    y = x.copy()
    x[2] = np.nan
    x[4] = 700
    ok = np.arange(COUNT) >= EVENT
    row = compare(Trace(x), Trace(y, ok))
    assert row["result"] == "different" and row["finite_mismatches"] == 1
    assert row["peak_index"] == 4 and row["peak_time_s"] == 4 / FS
    assert row["max_abs_hz"] == 640 and row["max_valid_post_hz"] == 0
    assert row["numeric_differences"] == 1 and row["post_differences"] == 0
    assert row["joint_valid_post"] == COUNT - EVENT
    x[EVENT:] = np.nan
    assert compare(Trace(x), Trace(y, ok))["result"] == "unavailable"
    assert compare(Trace(x), Trace(x, ok))["result"] == "unavailable"
    ok[:] = False
    assert compare(Trace(y), Trace(y, ok))["result"] == "unavailable"


@pytest.mark.parametrize("mode", ["match", "future", "failure", "unavailable"])
def test_evidence_does_not_promote_missing_or_leaking_pairs(
    tmp_path,
    monkeypatch,
    mode,
):
    def local(name, t, v):
        valid = np.ones(COUNT, dtype=bool)
        if mode == "failure":
            raise ArithmeticError("synthetic failure")
        if mode == "future":
            v[0] = v[-1]
        if mode == "unavailable":
            v[EVENT:] = np.nan
        return Trace(v, valid)

    monkeypatch.setattr(runner, "_local", local)
    (tmp_path / "traces").mkdir()
    rows, pair = runner._assess(
        tmp_path,
        "zcd",
        "ZeroCrossing",
        lambda t, v: Trace(v),
        "test",
    )
    assert len(rows) == 7
    assert pair["complete"] is (mode == "match")
    assert pair["decision"] == ("review" if mode == "match" else "incomplete")
    if mode == "failure":
        assert all("ArithmeticError" in r["registry_failure"] for r in rows)
        with np.load(tmp_path / rows[0]["trace"], allow_pickle=False) as z:
            assert "registry_hz" not in z and "p03_hz" in z
    if mode == "future":
        assert not pair["registry"]["checks"]["sag"]
        with np.load(tmp_path / rows[0]["trace"], allow_pickle=False) as z:
            assert z["p03_hz"][0] == z["voltage_pu"][0]
