"""Count observed solver calls including exceptions without changing results."""

import numpy as np
import pytest
from scripts.solver232 import wrap


def test_timed_solver_preserves_input_shape_and_errors():
    ledger = {}
    inverse = wrap(np.linalg.inv, ledger)
    np.testing.assert_array_equal(inverse(np.eye(2)), np.eye(2))
    with pytest.raises(np.linalg.LinAlgError):
        inverse(np.zeros((2, 2)))
    assert ledger["2x2"]["calls"] == 2
    assert ledger["2x2"]["errors"] == 1
    assert ledger["2x2"]["ns"] > 0
