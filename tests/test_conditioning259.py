import numpy as np
import pytest
from scipy.signal import lfilter
from scripts.conditioning259 import AGES, FS, TAPS, N, delivered, invert, signal, stream
from scripts.noise225 import noise_record

from openfreqbench.estimators.monophasic.f6_time_frequency.tkeo_backward import (
    TKEOBackwardV1,
)


@pytest.mark.parametrize("nominal", [50, 60])
@pytest.mark.parametrize("noise", ["clean", "gaussian", "ar1", "clustered"])
def test_scalar_and_chunk_decisions(nominal, noise):
    v, _ = signal("ramp_up", nominal, 259000)
    n, _ = noise_record(noise, N, 259000, fs=FS)
    for voltage in (v + n, lfilter(TAPS, [1], v + n)):
        hz, age, codes = stream(voltage)
        model = TKEOBackwardV1()
        blocks = [model.process_block(voltage[i : i + 257]) for i in range(0, N, 257)]
        ref_hz, valid, ref_codes = (np.concatenate(z) for z in zip(*blocks))
        np.testing.assert_array_equal(codes, ref_codes)
        np.testing.assert_array_equal(age >= 0, valid)
        np.testing.assert_allclose(hz[valid], ref_hz[valid], rtol=0, atol=1e-9)
        model.reset()
        assert model.snapshot().samples == 0
        scalar = [model.update(float(x))[2] for x in voltage]
        np.testing.assert_array_equal(codes, scalar)


def test_age_expiry_recovery_gaps_and_reset():
    v, _ = signal("tone", 60, 259000)
    v[2000:4500] = 0
    missing = np.zeros(N, bool)
    missing[3500:4500] = True
    missing[5500:] = True
    hz, age, codes = stream(v, missing)
    assert not np.isfinite(hz[missing]).any()
    for limit in AGES:
        d = delivered(hz, age, limit)
        assert np.isnan(d[3500:4500]).all()
        if limit < 1000:
            assert np.isnan(d[3000:3500]).all()
        assert np.isfinite(d[4500:5500]).any()
        assert np.isnan(d[5500:]).all()
    assert not (codes[4500:4503] == 1).any()
    assert (codes[4503:5500] == 1).any()


def test_zero_fresh_and_scaling():
    hz, age, code = stream(np.zeros(N))
    assert not (code == 1).any()
    assert np.isnan(delivered(hz, age, 500)).all()
    v, _ = signal("tone", 50, 259000)
    px, py, _, raw, code = invert(v)
    px2, py2, _, raw2, code2 = invert(2 * v)
    np.testing.assert_allclose(px2[3:], 4 * px[3:])
    np.testing.assert_allclose(py2[3:], 4 * py[3:])
    np.testing.assert_array_equal(code, code2)
    np.testing.assert_allclose(raw[code == 1], raw2[code == 1])


def test_long_hold_expires_and_recovers():
    v, _ = signal("tone", 60, 259000)
    v[2000:4700] = 0
    hz, age, _code = stream(v)
    for limit in AGES:
        d = delivered(hz, age, limit)
        assert np.isnan(d[4100:4700]).all()
        assert np.isfinite(d[4700:]).any()


def test_independent_scalar_energy_decisions():
    import math

    v, _ = signal("step", 50, 259001)
    noise, _ = noise_record("gaussian", N, 259001)
    v += noise
    px, py, _arg, _raw, codes = invert(v)
    for i in range(3, N):
        a, b, c, x = map(float, v[i - 3 : i + 1])
        ex = c * c - b * x
        ey = (c - b) ** 2 - (b - a) * (x - c)
        assert px[i] == pytest.approx(ex)
        assert py[i] == pytest.approx(ey)
        if abs(ex) <= 1e-10 or ey < 0:
            expected = 2
        else:
            z = 1 - ey / (2 * ex)
            if not -1 <= z <= 1:
                expected = 3
            else:
                f = math.acos(z) * FS / (2 * math.pi)
                expected = 1 if 10 <= f <= 120 else 4
        assert codes[i] == expected
