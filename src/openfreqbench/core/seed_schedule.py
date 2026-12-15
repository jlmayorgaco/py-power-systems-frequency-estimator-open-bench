"""
openfreqbench/core/seed_schedule.py

Reproducible independent seed schedule for Monte Carlo runs (OFB-027).

Why SeedSequence instead of sequential integers
────────────────────────────────────────────────
``range(42, 42 + n)`` produces *correlated* seeds: nearby integers often share
large sub-trees in common RNG period structure.  NumPy's ``SeedSequence``
applies a mixing hash so each child stream is statistically independent of
every other child, regardless of their positions in the schedule.

Replaying a schedule
─────────────────────
A schedule is fully determined by ``(master_seed, n)``.  Storing these two
integers in artifact metadata is sufficient to reconstruct every seed exactly:

    schedule = SeedSchedule(master_seed=artifact["provenance"]["master_seed"],
                            n=artifact["provenance"]["n_runs_attempted"])
    seeds = schedule.seeds()       # identical to the original run
"""

from __future__ import annotations

import hashlib
import json

import numpy as np


class SeedSchedule:
    """An immutable, replayable list of independent integer seeds.

    Args:
        master_seed: Root integer for ``numpy.random.SeedSequence``.
                     Use a fixed value for reproducibility.
        n:           Number of seeds to generate.
    """

    def __init__(self, master_seed: int, n: int) -> None:
        if n < 1:
            raise ValueError(f"n must be ≥ 1, got {n}")
        self.master_seed = int(master_seed)
        self.n = int(n)
        sq = np.random.SeedSequence(self.master_seed)
        children = sq.spawn(self.n)
        # Use the first 32-bit word from each child's initial state as the seed.
        # These are guaranteed to be independent by SeedSequence's design.
        self._seeds: list[int] = [
            int(child.generate_state(1, dtype=np.uint32)[0]) for child in children
        ]

    def seeds(self) -> list[int]:
        """Return the full ordered seed list."""
        return list(self._seeds)

    def seed_hash(self) -> str:
        """SHA-256 hex digest (first 16 chars) of the serialised seed list.

        Stored in artifact provenance so readers can verify they are using
        the correct schedule without storing all seeds explicitly.
        """
        payload = json.dumps(self._seeds)
        return hashlib.sha256(payload.encode()).hexdigest()[:16]

    def __repr__(self) -> str:
        return f"SeedSchedule(master_seed={self.master_seed}, n={self.n})"
