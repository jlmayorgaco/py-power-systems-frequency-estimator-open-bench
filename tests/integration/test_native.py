"""Exercise the optional CPU library against the real Q1 scalar implementation."""

from dataclasses import astuple

import numpy as np
import pytest

from openfreqbench.adapters.native import NativeBackend
from openfreqbench.runners.paired import registered_method, run_registered_pairs
from openfreqbench.scenarios.g4.ibr_fault_v1 import IbrFaultV1

METHODS = ("ZeroCrossing", "EKF_Freq")


def test_missing_library_fails_explicitly(tmp_path):
    with pytest.raises(FileNotFoundError):
        NativeBackend(tmp_path / "missing")


@pytest.mark.parametrize(
    "params",
    [{}, {"mode": "step", "post_hz": 61.0, "rocof_hz_s": None}],
)
def test_complete_sweeps_match_frequency_masks_and_window_metrics(native, params):
    kwargs = dict(
        scenario=IbrFaultV1(duration_s=1.1, **params),
        method_names=METHODS,
        master_seed=42,
        n_runs=2,
    )
    scalar = list(run_registered_pairs(**kwargs))
    block = list(run_registered_pairs(**kwargs, method_factory=native))
    assert len(scalar) == len(block) == 2
    for a, b in zip(scalar, block, strict=True):
        assert (a.case.seed, a.signal_sha256) == (b.case.seed, b.signal_sha256)
        np.testing.assert_array_equal(a.case.reference_hz, b.case.reference_hz)
        for name, x, y in zip(METHODS, a.predictions, b.predictions, strict=True):
            assert x.method_id == y.method_id == name
            assert (x.backend, y.backend) == ("python-sample", "cpp-block-v1")
            np.testing.assert_array_equal(x.valid, y.valid)
            np.testing.assert_allclose(
                x.frequency_hz,
                y.frequency_hz,
                rtol=0,
                atol=1e-8,
                equal_nan=False,
            )
            assert len(x.scores) == 3
            for left, right in zip(x.scores, y.scores, strict=True):
                assert astuple(left)[:5] == astuple(right)[:5]
                assert left.status == "ok"
                np.testing.assert_allclose(
                    astuple(left)[5:],
                    astuple(right)[5:],
                    rtol=0,
                    atol=1e-8,
                )


@pytest.mark.parametrize("name", METHODS)
@pytest.mark.parametrize("hz", [0, 59.4, 60.6])
def test_prefix_reset_noncontiguous_data_and_warmup(native, name, hz):
    method = native(name)
    fs = 4800.0
    t = np.arange(2400) / (2 * fs)
    v = np.sin(2 * np.pi * hz * t)[::2]
    if hz:
        v[410:500] = 0
        v[630:] *= 1e-10
    original = v.copy()
    implementation = registered_method(name).create(fs, 60)
    implementation.reset()
    readings = [
        implementation.update(float(x), timestamp=i / fs) for i, x in enumerate(v)
    ]
    values, flags = method.compute(v, fs, 60)
    np.testing.assert_array_equal(original, v)
    np.testing.assert_allclose(
        values,
        [x.frequency_hz for x in readings],
        atol=1e-8,
        rtol=0,
        equal_nan=False,
    )
    np.testing.assert_array_equal(flags, [x.valid for x in readings])
    for end in (1, 4, 5, 161, 530, 1100):
        head, mask = method.compute(v[:end], fs, 60)
        np.testing.assert_array_equal(head, values[:end])
        np.testing.assert_array_equal(mask, flags[:end])


def test_unsupported_configuration_never_falls_back(native):
    with pytest.raises(ValueError, match="Unsupported"):
        native("MUSIC")
    for name in METHODS:
        compute = native(name).compute
        for bad in (
            np.empty(0),
            np.zeros((1, 1)),
            np.array([np.nan]),
            np.array([np.inf]),
        ):
            with pytest.raises(ValueError, match="finite 1D"):
                compute(bad, 10000, 60)
        with pytest.raises(ValueError, match="nominal"):
            compute(np.ones(30), 10000, 50)
        with pytest.raises(ValueError, match="kernel rejected"):
            compute(np.ones(30), 0, 60)
