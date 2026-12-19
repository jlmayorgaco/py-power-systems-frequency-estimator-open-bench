"""Guard the repeated decomposition timings against invalid comparisons."""

import numpy as np
import pytest
from scripts.interleave232 import order, validate


def test_every_round_reorders_the_same_sixty_blocks():
    rounds = order()
    assert len(rounds) == 5
    assert rounds == order()
    assert all(sorted(row) == list(range(60)) for row in rounds)
    assert len({tuple(r) for r in rounds}) == 5


def test_lost_reports_cannot_create_a_speed_ratio():
    expected = np.array([np.nan, 59.0, 60.0])
    assert validate(expected, expected) == 0.0
    with pytest.raises(AssertionError):
        validate(np.array([np.nan, np.nan, 60.0]), expected)
    with pytest.raises(AssertionError):
        validate(expected + 1e-5, expected)
    with pytest.raises(ValueError):
        validate(expected[:-1], expected)
