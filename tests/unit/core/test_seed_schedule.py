"""Unit tests for core/seed_schedule.py (OFB-027)."""

from __future__ import annotations

import pytest

from openfreqbench.core.seed_schedule import SeedSchedule


def test_seeds_length():
    s = SeedSchedule(master_seed=0, n=10)
    assert len(s.seeds()) == 10


def test_seeds_are_ints():
    s = SeedSchedule(master_seed=42, n=5)
    for seed in s.seeds():
        assert isinstance(seed, int)


def test_seeds_reproducible():
    """Same master_seed + n always produces the same list."""
    s1 = SeedSchedule(master_seed=7, n=20)
    s2 = SeedSchedule(master_seed=7, n=20)
    assert s1.seeds() == s2.seeds()


def test_seeds_differ_by_master():
    """Different master seeds produce different schedules."""
    s1 = SeedSchedule(master_seed=1, n=10)
    s2 = SeedSchedule(master_seed=2, n=10)
    assert s1.seeds() != s2.seeds()


def test_seeds_are_independent():
    """Adjacent seeds should not be sequential integers."""
    s = SeedSchedule(master_seed=0, n=50)
    seeds = s.seeds()
    diffs = [seeds[i + 1] - seeds[i] for i in range(len(seeds) - 1)]
    # If sequential, all diffs would be 1. With SeedSequence they won't be.
    assert not all(d == 1 for d in diffs)


def test_seed_hash_is_string():
    s = SeedSchedule(master_seed=0, n=5)
    assert isinstance(s.seed_hash(), str)
    assert len(s.seed_hash()) == 16  # first 16 chars of SHA-256


def test_seed_hash_reproducible():
    s1 = SeedSchedule(master_seed=99, n=8)
    s2 = SeedSchedule(master_seed=99, n=8)
    assert s1.seed_hash() == s2.seed_hash()


def test_seed_hash_differs_by_seeds():
    s1 = SeedSchedule(master_seed=1, n=8)
    s2 = SeedSchedule(master_seed=2, n=8)
    assert s1.seed_hash() != s2.seed_hash()


def test_n_zero_raises():
    with pytest.raises(ValueError):
        SeedSchedule(master_seed=0, n=0)


def test_repr():
    s = SeedSchedule(master_seed=42, n=10)
    assert "42" in repr(s)
    assert "10" in repr(s)
