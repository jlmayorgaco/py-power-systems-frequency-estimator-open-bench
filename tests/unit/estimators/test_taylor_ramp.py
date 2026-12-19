"""An analytic chirp with its nominal frequency at the frame centre."""

import numpy as np
import pytest

from openfreqbench.estimators.registry import EstimatorRegistry


@pytest.mark.parametrize("name", ["DynamicPhasor", "TFT"])
@pytest.mark.parametrize("f0", [50, 60])
@pytest.mark.parametrize("slope", [-1, 0, 1])
def test_signed_chirp(name, f0, slope):
    fs = f0 * 160
    est = EstimatorRegistry.build(name, {"nominal_hz": f0, "fs": fs})
    t = (np.arange(512) - 255.5) / fs
    v = np.cos(2 * np.pi * (f0 * t + slope * t * t / 2) + 0.32)
    out = [est.update(x) for x in v]
    assert not any(r.valid for r in out[:-1])
    assert out[-1].valid
    assert out[-1].frequency_hz == pytest.approx(f0, abs=1e-4)
    assert out[-1].rocof_hz_s == pytest.approx(slope, abs=0.002)
    assert not [est.update(0.0) for _ in v][-1].valid


@pytest.mark.parametrize("name", ["DynamicPhasor", "TFT"])
def test_overlap_matches_batch(name):
    est = EstimatorRegistry.build(name, {"window_size": 255, "taylor_order": 1})
    t = np.arange(1500) / 10000
    v = np.sin(2 * np.pi * (60 * t + 0.5 * t * t))
    trace = [est.update(x) for x in v]
    assert all(np.isnan(x.rocof_hz_s) for x in trace)
    np.testing.assert_allclose(
        [x.frequency_hz for x in trace],
        est.run(v),
        rtol=0,
        atol=1e-12,
    )
