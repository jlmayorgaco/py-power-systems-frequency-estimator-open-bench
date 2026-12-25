"""Opt-in validity policy shared by the window methods of #304."""

from __future__ import annotations

from collections import deque
from typing import Any

import numpy as np


def requires_in_band(config: dict[str, Any], method: str) -> bool:
    """Return whether ``validity_policy`` selects "in-band-v1".

    "legacy-v1" (default) keeps the published mask. "in-band-v1" reports
    ``valid=False`` while the method has no in-band estimate of its own. The
    delivered frequency is the same finite value under both policies.
    """
    policy = config.get("validity_policy", "legacy-v1")
    if policy not in ("legacy-v1", "in-band-v1"):
        raise ValueError(f"Unknown {method} validity_policy: {policy!r}")
    return bool(policy == "in-band-v1")


def oscillates(samples: deque[float] | np.ndarray[Any, Any]) -> bool:
    """Return False for a constant window (silence, DC) or non-finite input.

    The test is exact. An amplitude threshold would need the voltage scale,
    which the estimators do not know.
    """
    return bool(0.0 < np.ptp(np.asarray(samples, dtype=float)) < np.inf)
