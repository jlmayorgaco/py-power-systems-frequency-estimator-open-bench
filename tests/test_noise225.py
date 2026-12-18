"""Negative and analytic checks for the locked noise experiment."""

import json
from pathlib import Path

import numpy as np
import pytest
from scripts.noise225 import noise_record
from scripts.noise225_report import validate_distribution, validate_pair, validate_seeds

P = json.loads(Path("docs/next/protocols/noise225.json").read_text(encoding="utf8"))


def test_pair_and_split_reject_mismatch():
    with pytest.raises(ValueError, match="paired"):
        validate_pair(["a", "b"], ["a", "c"])
    with pytest.raises(ValueError, match="Duplicated"):
        validate_seeds({"calibration_seed": 1, "confirmation_seed": 1})


def test_no_hidden_record_normalization():
    for kind in P["kinds"]:
        x, a = noise_record(kind, 8001, [225100, 3], snr_db=40)
        y, b = noise_record(kind, 8001, [225100, 3], snr_db=30)
        np.testing.assert_allclose(y, x * np.sqrt(10), rtol=1e-12, atol=1e-15)
        np.testing.assert_array_equal(a, b)
        assert not np.isclose(np.mean(x * x), 0.5e-4, rtol=1e-8, atol=0)


def test_wrong_burst_distribution_rejected():
    validate_distribution(1, 0.01, 50, "clustered", P)
    with pytest.raises(ValueError, match="length"):
        validate_distribution(1, 0.01, 1, "clustered", P)
    with pytest.raises(ValueError, match="occupancy"):
        validate_distribution(1, 0.1, 50, "clustered", P)
    with pytest.raises(ValueError, match="power"):
        validate_distribution(2, 0.01, 50, "clustered", P)


def test_stationary_zero_pulses_retained():
    _, active = noise_record("clustered", 10, [225100, 1])
    assert not active.any()
    x, _ = noise_record("clustered", 10, [225100, 1])
    assert np.any(x != 0)
