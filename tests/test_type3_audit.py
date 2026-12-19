"""Independent trapezoidal Type-3 PLL oracle and sensitivity controls."""

import numpy as np
import pytest

from openfreqbench.experimental.type3 import Type3SOGIPLL


def oracle(voltage, nominal, fs=10000, *, third_sign=1, initial_i2=0.0):
    dt = 1 / fs
    k = np.sqrt(2.0)
    matrix = np.array([[-k, 1.0], [-1.0, 0.0]])
    state = np.zeros(2)
    theta = previous = i1 = i2 = 0.0
    i2 = initial_i2
    w0 = omega = 2 * np.pi * nominal
    frequencies, valid = [], []
    eye = np.eye(2)
    for n, value in enumerate(voltage):
        # Trapezoidal integration with the preceding frequency held over the step.
        scale = dt * omega / 2
        rhs = (eye + scale * matrix) @ state + scale * np.array(
            [k * (previous + value), 0.0],
        )
        state = np.linalg.solve(eye - scale * matrix, rhs)
        a, b = state
        magnitude = np.hypot(a, b)
        error = (a * np.cos(theta) - b * np.sin(theta)) / max(magnitude, 1e-9)
        next_i1 = i1 + dt * error
        next_i2 = i2 + dt * next_i1
        raw = w0 + 75 * error + 1875 * next_i1 + third_sign * 15625 * next_i2
        lo, hi = 2 * np.pi * (nominal - 10), 2 * np.pi * (nominal + 10)
        saturated = raw < lo or raw > hi
        omega = np.clip(raw, lo, hi)
        if not saturated:
            i1, i2 = next_i1, next_i2
        theta = (theta + dt * omega + np.pi) % (2 * np.pi) - np.pi
        frequencies.append(omega / (2 * np.pi))
        valid.append(
            n + 1 > round(fs / nominal) and magnitude >= 1e-3 and not saturated,
        )
        previous = value
    return np.asarray(frequencies), np.asarray(valid)


def fixture(nominal):
    t = np.arange(2400) / 10000
    u = np.maximum(t - 0.08, 0)
    phase = 0.43 + 2 * np.pi * ((nominal - 1.7) * t + 2 * u**2)
    phase[t >= 0.14] += 0.6
    return t, np.sin(phase) * np.where(t >= 0.17, 0.7, 1.0)


@pytest.mark.parametrize("nominal", [50.0, 60.0])
def test_scalar_and_block_against_independent_oracle(nominal):
    t, v = fixture(nominal)
    expected, mask = oracle(v, nominal)
    model = Type3SOGIPLL(config=dict(fs=10000, nominal_hz=nominal))
    outputs = [model.update(float(x), float(s)) for x, s in zip(v, t, strict=True)]
    np.testing.assert_allclose(
        [o.frequency_hz for o in outputs],
        expected,
        atol=2e-10,
        rtol=0,
    )
    np.testing.assert_array_equal([o.valid for o in outputs], mask)
    model.reset()
    times, hz, valid = model.update_many(v, t)
    np.testing.assert_array_equal(times, t)
    np.testing.assert_allclose(hz, expected, atol=2e-10, rtol=0)
    np.testing.assert_array_equal(valid, mask)
    model.reset()
    pieces = [
        model.update_many(v[a:b], t[a:b])
        for a, b in ((0, 711), (711, 1600), (1600, len(t)))
    ]
    for index, target in enumerate((t, expected, mask)):
        combined = np.concatenate([piece[index] for piece in pieces])
        np.testing.assert_allclose(combined, target, atol=2e-10, rtol=0)


@pytest.mark.parametrize("mutation", [dict(third_sign=-1), dict(initial_i2=0.0004)])
def test_oracle_rejects_reversed_third_term_and_persisting_second_integral(mutation):
    _, v = fixture(60.0)
    correct, mask = oracle(v, 60.0)
    mutant, mutant_mask = oracle(v, 60.0, **mutation)
    assert np.max(np.abs(correct - mutant)) > 0.1 or not np.array_equal(
        mask,
        mutant_mask,
    )


def test_reset_rejects_actual_carry_over_of_second_integral():
    t, v = fixture(60.0)
    model = Type3SOGIPLL()
    model.update_many(v, t)
    leak = model._i2
    assert abs(leak) > 1e-10
    model.reset()
    assert model._i2 == 0
    _, actual, _ = model.update_many(v, t)
    mutant, _ = oracle(v, 60.0, initial_i2=leak)
    assert np.max(np.abs(actual - mutant)) > 1e-5
    np.testing.assert_allclose(actual, oracle(v, 60.0)[0], atol=2e-10, rtol=0)
