import numpy as np
import pytest
from scripts.profile232 import block, check_reuse, measure, parity, scalar, summary

from openfreqbench.application.panel_signals import generate


def test_streaming_parity():
    _, voltage, _, _ = generate("F34", 0)
    parity(scalar(voltage), block(voltage))


def test_reuse_identity():
    check_reuse()


def test_measurement_contract():
    rows = measure({"a": lambda: np.ones(3)}, 5)
    assert len(rows) == 5
    assert summary(rows)["a"]["minimum"] <= summary(rows)["a"]["median"]
    with pytest.raises(ValueError):
        measure({}, 0)
