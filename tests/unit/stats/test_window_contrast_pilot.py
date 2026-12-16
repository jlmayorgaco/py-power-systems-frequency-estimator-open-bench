"""Input integrity for the synthetic window-contrast pilot output."""

from copy import deepcopy

import pytest
from scripts.pilot_window_contrast import validate_pilot_rows


def rows_for_seeds(seeds=(310001, 310002)):
    rows = []
    for seed in seeds:
        for sign in (-1, 1):
            identity = f"signal-{seed}-{sign}"
            for window in ("1cycle", "100ms"):
                for method in ("EKF_Freq", "ZeroCrossing"):
                    rows.append(
                        {
                            "seed": seed,
                            "sign": sign,
                            "window": window,
                            "method": method,
                            "signal_sha256": identity,
                        },
                    )
    return rows


def test_exactly_eight_rows_per_seed_with_unique_paired_signals():
    rows = rows_for_seeds()
    validate_pilot_rows(rows, (310001, 310002))
    malformed = deepcopy(rows)
    malformed.pop()
    with pytest.raises(ValueError, match="exactly 8"):
        validate_pilot_rows(malformed, (310001, 310002))


def test_duplicate_seed_sign_signal_identity_is_rejected():
    rows = rows_for_seeds()
    for row in rows:
        if row["seed"] == 310002 and row["sign"] == 1:
            row["signal_sha256"] = "signal-310001-1"
    with pytest.raises(ValueError, match="unique signal hash"):
        validate_pilot_rows(rows, (310001, 310002))
