from __future__ import annotations

import numpy as np
import pytest
from scripts.rls_history import (
    BRANCH,
    EVENT,
    batch_reference,
    common_support,
    fixture,
    poles,
    project,
    replay,
)


def test_projection_and_root_classes():
    assert poles(np.array([3.0, -1.0]))[0] == 0
    assert np.isnan(poles(np.array([3.0, -1.0]))[1])
    projected = project(3.0, -0.1, 0.95)
    assert poles(projected)[0] == 1
    assert np.isclose(poles(projected)[2], 0.95)


def test_branch_prefix_and_independent_batch():
    _, v, _ = fixture("composite", True)
    base, _ = replay(v[:2110])
    for arm in ("lambda", "radius", "feedback"):
        for timing in ("single", "persistent"):
            changed, _ = replay(v[:2110], arm, timing)
            np.testing.assert_array_equal(changed[:BRANCH], base[:BRANCH])
            np.testing.assert_array_equal(changed[BRANCH, :6], base[BRANCH, :6])
    _rows, checks = replay(v[:2110], "feedback", "whole")
    assert checks and max(c["coefficient_error"] for c in checks) < 1e-7


def test_fixture_history_and_batch_prior():
    _, a, _ = fixture("phase", False)
    _, b, _ = fixture("phase", True)
    np.testing.assert_array_equal(a[EVENT:], b[EVENT:])
    theta, cond = batch_reference(
        np.zeros((3, 2)),
        np.zeros(3),
        0.995,
        np.array([1.0, -1.0]),
    )
    np.testing.assert_allclose(theta, [1.0, -1.0])
    assert np.isfinite(cond)


def test_composite_suffix_and_missing_support():
    _, clean, _ = fixture("composite", False)
    _, noisy, _ = fixture("composite", True)
    np.testing.assert_array_equal(clean[EVENT:], noisy[EVENT:])
    assert np.any(clean[:EVENT] != noisy[:EVENT])
    rows = np.zeros((3, 24))
    rows[:, 22] = np.nan
    with pytest.raises(ValueError, match="No common"):
        common_support({"missing": rows})


def test_invalid_policy_rejected():
    with pytest.raises(ValueError, match="Unknown intervention"):
        replay(np.zeros(3), "unknown")
    with pytest.raises(ValueError, match="Unknown timing"):
        replay(np.zeros(3), "baseline", "unknown")


def test_historical_fixture_matches_230():
    from openfreqbench.application.control_audit import fixture as fixture_230

    t, v, ref = fixture("historical", True)
    old_t, old_v = fixture_230("composite")
    np.testing.assert_array_equal(t, old_t)
    np.testing.assert_array_equal(v, old_v)
    np.testing.assert_allclose(ref, 60 - 2 * np.maximum(t - t[EVENT], 0))


def test_changed_source_rejected_before_import(tmp_path):
    from scripts.rls_history import historical

    package = tmp_path / "estimators"
    package.mkdir()
    (package / "__init__.py").write_text("raise AssertionError", encoding="utf8")
    with pytest.raises(ValueError, match="pinned Git blob"):
        historical(tmp_path, np.zeros(3), np.zeros(3))
