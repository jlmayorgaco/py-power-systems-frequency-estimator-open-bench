import pytest
from scripts.accel244 import fixtures, portable, run_batch


def test_worker_parity_and_masks():
    data = fixtures(8, samples=501)
    expected = run_batch(data, portable, 1)
    for workers in (2, 4):
        assert run_batch(data, portable, workers) == expected
    assert all(n > 0 and age == 84 for _, n, age in expected)


def test_missing_rejected():
    y, truth, valid, age = fixtures(1, 101)
    valid[:] = False
    with pytest.raises(ValueError, match="No valid"):
        run_batch((y, truth, valid, age), portable, 1)
