"""Negative controls for paired replay and performance evidence."""

import math

import numpy as np
import pytest
from scripts.bench_panel233 import deviation
from scripts.panel_backend233 import identity, initialize
from scripts.report233 import keys, timing_value

from openfreqbench.application.panel_protocol import checkpoint_id
from openfreqbench.application.panel_signals import BLOCKS, PRIMARY


def test_accelerated_checkpoints_bind_the_actual_library(tmp_path):
    lib = tmp_path / "fixture.so"
    lib.write_bytes(b"fixture")
    first = identity(lib)
    base = {"adapter_sha256": "a" * 64}
    assert checkpoint_id("profile", base) != checkpoint_id(
        "profile",
        {**base, "optional_backend": first},
    )
    lib.write_bytes(b"different")
    assert first != identity(lib)
    with pytest.raises(ValueError, match="Changed filter backend"):
        initialize(tmp_path, [], lib, first)


def test_filter_report_rejects_duplicates_and_label_changes():
    values = [
        dict(method=m, block=b, case=c)
        for c in PRIMARY
        for b in range(BLOCKS)
        for m in ("ipdft", "tft")
    ]
    assert len(keys(values)) == 4800
    for bad in [
        values[:-1],
        [*values, values[-1]],
        [*values[:-1], values[0]],
        [*values[:-1], {**values[-1], "case": "N01"}],
    ]:
        with pytest.raises(ValueError, match="exact paired"):
            keys(bad)


@pytest.mark.parametrize("value", [math.inf, math.nan, -1.0, 0.0])
def test_reject_nonpositive_or_invalid_elapsed_time(value):
    with pytest.raises(ValueError, match="per-method time"):
        timing_value({"prediction_tft": value}, "tft")


def test_filter_error_check_fails_closed():
    x = np.array([60.0, 61.0, 62.0])
    assert deviation(x.copy(), x) == 0
    for changed in (
        np.roll(x, 1),
        np.ma.masked_all(3),
        x + 1e-6,
        x[1:],
        x.astype(np.float32),
        x * np.nan,
    ):
        with pytest.raises(ValueError, match="Frequency or validity"):
            deviation(changed, x)
