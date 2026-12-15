"""Tests for the offline Python function adapter."""

import numpy as np
import pytest

from openfreqbench.adapters.python_function import python_function
from openfreqbench.application.paired import EventCase, run_paired
from openfreqbench.application.protocol import EvaluationProtocol


def _case(seed):
    fs = 1000.0
    t = np.arange(600, dtype=float) / fs
    return EventCase(
        "test",
        seed,
        fs,
        60.0,
        0.1,
        t,
        np.sin(2 * np.pi * 60 * t),
        np.full(t.size, 60.0),
    )


def test_offline_function_runs_paired_without_mutating_input():
    seen = []

    def constant(t, v):
        seen.append((t.copy(), v.copy()))
        t[:] = -1
        v[:] = 0
        return np.full(v.size, 60.0)

    method = python_function("constant", constant)
    other = python_function("other", lambda t, v: np.full(v.size, 60.0))
    trial = next(run_paired(_case, [method, other], [3]))
    assert trial.predictions[0].backend == "python-function-offline-v1"
    assert all(p.valid.all() for p in trial.predictions)
    assert all(s.rmse_hz == 0 for s in trial.predictions[0].scores)
    np.testing.assert_array_equal(seen[0][0], trial.case.t_s)
    np.testing.assert_array_equal(seen[0][1], trial.case.v_pu)
    assert np.any(trial.case.v_pu != 0)
    assert not trial.predictions[0].frequency_hz.flags.writeable


def test_explicit_mask_and_nonfinite_values_are_combined():
    def estimate(t, v):
        values = np.full(v.size, 60.0)
        values[0] = np.inf
        values[1] = np.nan
        mask = np.ones(v.size, dtype=bool)
        mask[2] = False
        return values, mask

    values, valid = python_function("masked", estimate).compute(np.ones(5), 1000, 60)
    assert np.isnan(values[:2]).all()
    np.testing.assert_array_equal(valid, [False, False, False, True, True])


@pytest.mark.parametrize(
    "result",
    [
        np.ones(4),
        np.ones((5, 1)),
        np.ones(5, dtype=complex),
        np.array(["60"] * 5),
        (np.ones(5), np.ones(5, dtype=int)),
        (np.ones(5), np.ones(4, dtype=bool)),
        (np.ones(5), None),
    ],
)
def test_invalid_output_is_rejected(result):
    method = python_function("bad", lambda t, v: result)
    with pytest.raises(ValueError, match="bad"):
        method.compute(np.ones(5), 1000, 60)


@pytest.mark.parametrize(
    "options",
    [
        {"mode": "online"},
        {"units": "rad/s"},
        {"units": "mHz"},
    ],
)
def test_unsupported_contract_is_rejected(options):
    with pytest.raises(ValueError):
        python_function("bad", lambda t, v: v, **options)


def test_invalid_name_and_function():
    with pytest.raises(ValueError):
        python_function(" ", lambda t, v: v)
    with pytest.raises(TypeError):
        python_function("bad", None)


@pytest.mark.parametrize(
    "voltage,fs,nominal",
    [
        (np.ones((3, 1)), 1000, 60),
        (np.array([np.nan]), 1000, 60),
        (np.ones(3), 0, 60),
        (np.ones(3), 1000, float("inf")),
    ],
)
def test_invalid_input_is_rejected(voltage, fs, nominal):
    method = python_function("bad", lambda t, v: v)
    with pytest.raises(ValueError):
        method.compute(voltage, fs, nominal)


def test_function_exception_propagates():
    def fail(t, v):
        raise RuntimeError("external failure")

    with pytest.raises(RuntimeError, match="external failure"):
        python_function("fail", fail).compute(np.ones(5), 1000, 60)


def test_stationary_protocol_with_offline_functions():
    methods = [
        python_function(name, lambda t, v: np.full(v.size, 60.0)) for name in ("a", "b")
    ]
    protocol = EvaluationProtocol.stationary(0.1, 0.2)
    trial = next(run_paired(_case, methods, [1], protocol=protocol))
    assert all(p.scores[0].rmse_hz == 0 for p in trial.predictions)
