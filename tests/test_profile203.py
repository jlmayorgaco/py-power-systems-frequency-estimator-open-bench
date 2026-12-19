"""Fast failure controls for the retrospective CKF parity gate."""

import numpy as np
import pytest
from scripts.profile203 import REVISIONS, SCENARIOS, validate_parity


def test_profile_revisions_and_workloads_are_explicit():
    assert len(REVISIONS) == 2 and all(len(r) == 40 for r in REVISIONS)
    assert len(set(SCENARIOS)) == 3


def test_parity_rejects_changed_masks_and_values():
    a = dict(y=np.array([60.0, 61.0, 62.0]), valid=np.array([False, True, True]))
    b = dict(y=a["y"].copy(), valid=a["valid"].copy())
    assert validate_parity(a, b) == 0
    b["valid"][0] = True
    with pytest.raises(ValueError, match="masks"):
        validate_parity(a, b)
    b["valid"][0] = False
    b["y"][1] += 1e-5
    with pytest.raises(ValueError, match="Frequency"):
        validate_parity(a, b)
