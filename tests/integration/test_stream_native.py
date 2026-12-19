"""ABI v2 reference parity and instance isolation."""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path

import numpy as np
import pytest

from openfreqbench.adapters.stream import METHODS, NativeStream
from openfreqbench.estimators.monophasic.f6_time_frequency.tkeo_backward import (
    TKEOBackwardV1,
)
from openfreqbench.estimators.registry import EstimatorRegistry

pytestmark = pytest.mark.skipif(
    not os.getenv("OFB_NATIVE_LIBRARY"),
    reason="Optional C++17 build",
)


def make(name):
    return NativeStream(Path(os.environ["OFB_NATIVE_LIBRARY"]), name, -0.1)


@pytest.mark.parametrize("name", METHODS)
def test_parity(name):
    t = np.arange(8001) / 10000
    v = np.cos(2 * np.pi * (59.3 * t + t * t) + 0.27)
    v[3000:] *= 0.75
    instance = make(name)
    complete = instance.push(v)
    instance.reset()
    chunks = np.split(v, [0, 1, 2, 3, 5, 64, 257, 3030, 3031, 4096, 8001])
    got = [
        np.concatenate(arrays)
        for arrays in zip(*(instance.push(x) for x in chunks), strict=True)
    ]
    for a, b in zip(complete, got, strict=True):
        np.testing.assert_array_equal(a, b)
    times, hz, valid, codes = got
    np.testing.assert_array_equal(times, t - 0.1)
    if name == "TKEOBackwardV1":
        expected, mask, decisions = TKEOBackwardV1().process_block(v)
    else:
        method = EstimatorRegistry.build(name)
        rows = [method.update(float(x), float(ti)) for x, ti in zip(v, t, strict=True)]
        expected = np.array([p.frequency_hz for p in rows])
        mask = np.array([p.valid for p in rows])
        decisions = np.ones(len(t), dtype=np.uint8)
        if name == "ZeroCrossing":
            method.reset()
            for i, x in enumerate(v):
                method.update(float(x))
                decisions[i] = {"fresh": 1, "rejected": 4}.get(method.decision, 0)
    np.testing.assert_array_equal(mask, valid)
    np.testing.assert_array_equal(decisions, codes)
    np.testing.assert_allclose(expected, hz, atol=1e-8, rtol=1e-10)


def test_invalid_blocks_are_atomic_and_instances_disjoint():
    stream = make("TKEOBackwardV1")
    v = np.cos(np.arange(1024) * 0.02)[::2]
    for bad in [
        v[:, None],
        v.astype("f4"),
        np.array([0.0, 1.0, np.nan]),
        np.ones(65537),
        np.array([1e10]),
        np.ma.masked_array(v),
    ]:
        with pytest.raises(ValueError):
            stream.push(bad)
    expected = stream.push(v)
    assert stream._lib.ofb_stream_init(stream._state, 1, 1, 0.0) == 1
    assert stream._lib.ofb_stream_push(None, 256, None, 0, None, None, None, None) == 1
    with ThreadPoolExecutor(max_workers=4) as pool:
        for result in pool.map(lambda _: make("TKEOBackwardV1").push(v), range(8)):
            for a, b in zip(expected, result, strict=True):
                np.testing.assert_array_equal(a, b)
