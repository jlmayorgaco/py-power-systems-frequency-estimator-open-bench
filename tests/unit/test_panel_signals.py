"""Physical checks against analytic references independent of the runner."""

import numpy as np
import pytest

from openfreqbench.application.panel_analysis import weighted_blocks
from openfreqbench.application.panel_signals import CONDITIONS, PRIMARY, generate


def test_panel_geometry_and_reference_calibrators():
    assert tuple(f"F{i:02}" for i in range(1, 41)) == PRIMARY
    assert set(CONDITIONS) - set(PRIMARY) == {"N01", "N02", "N03", "H01", "H02"}
    t, tone, _, phi = generate("F32", 12)
    u = np.arange(5001) / 10000
    noise = tone[3000:] - np.sin(phi + 120 * np.pi * u)
    for code in PRIMARY:
        clock, v, ref, phase = generate(code, 12)
        assert phase == phi
        np.testing.assert_array_equal(clock, t)
        assert v.shape == ref.shape == (8001,)
        assert np.isfinite(v).all()
        np.testing.assert_array_equal(ref[:3000], 60)
    np.testing.assert_allclose(generate("F01", 12)[2][3000:], 60 - 2 * u)
    np.testing.assert_allclose(generate("F09", 12)[2][3000:], 60 + 20 * u)
    np.testing.assert_allclose(
        generate("F18", 12)[2][3000:],
        60 + 0.2 * np.cos(4 * np.pi * u),
    )
    np.testing.assert_allclose(
        generate("F28", 12)[2][3000:],
        60 + np.exp(-5 * u) * np.cos(8 * np.pi * u),
    )
    np.testing.assert_array_equal(generate("F31", 12)[2][3000:], 61)
    for code in ("F20", "F21", "F22", "F25", "F33"):
        np.testing.assert_array_equal(generate(code, 12)[2], 60)
    for code, sign in (("F34", 1), ("F38", -1)):
        ideal = 0.75 * np.sin(
            phi + 120 * np.pi * u - 2 * np.pi * u**2 + sign * np.pi / 4,
        ) + 0.15 * np.exp(-u / 0.03)
        np.testing.assert_allclose(
            generate(code, 12)[1][3000:] - noise,
            ideal,
            rtol=0,
            atol=2e-13,
        )


def test_coupled_noise_power_and_history():
    for b in (0, 17, 59):
        for short, long in (("H01", "F34"), ("H02", "F32")):
            t, v, ref, phase = generate(short, b)
            full = generate(long, b)
            assert len(t) == 6001 and t[1000] == 0.1 and phase == full[3]
            np.testing.assert_array_equal(v, full[1][2000:])
            np.testing.assert_array_equal(ref, full[2][2000:])
        white = generate("F34", b)[1]
        strong = generate("F35", b)[1]
        ideal = (10 * white - strong) / 9
        pooled = []
        for code in ("F34", "N01", "N02", "N03"):
            z = (generate(code, b)[1] - ideal) * np.sqrt(2 * 1e5)
            pooled.append(np.mean(z * z))
            if code == "N01":
                assert 0.9 < np.corrcoef(z[:-1], z[1:])[0, 1] < 0.99
            if code == "N03":
                assert 25 < np.count_nonzero(np.abs(z) > 1e-9) < 135
        assert np.allclose(pooled, 1, atol=0.55)


def test_weighting_preserves_each_draw_and_excludes_control_cases():
    x = np.arange(60)[:, None] + np.zeros(16)
    cases = {case: x + float(int(case[1:]) <= 9) for case in PRIMARY}
    cases["N01"] = x + 999
    out = weighted_blocks(cases)
    assert len(out) == 12
    np.testing.assert_allclose(out["equal_cases"], x + 9 / 40)
    np.testing.assert_allclose(out["equal_families"], x + 1 / 10)
    np.testing.assert_allclose(out["Ramp"], x + 1)
    cases["F01"] = x[:-1]
    with pytest.raises(ValueError, match="60 by 16"):
        weighted_blocks(cases)


@pytest.mark.parametrize(
    "case,block",
    [("F00", 0), ("F01", -1), ("F01", 60), ("N03", True)],
)
def test_unknown_jobs_fail_closed(case, block):
    with pytest.raises(ValueError, match="Unknown"):
        generate(case, block)
