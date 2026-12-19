"""Report-time sensitivity of paired onset RMSE across a complete panel."""

from __future__ import annotations

from itertools import combinations
from typing import Any

import numpy as np
from numpy.typing import NDArray


def timing_rows(
    case: str,
    methods: list[str],
    errors: NDArray[np.float64],
) -> list[dict[str, Any]]:
    """Compare methods at each report position in the 20 ms onset window.

    Errors are in Hz, indexed by block, method, and post-event sample at 10 kHz.
    A 50 Hz schedule has one report and a 100 Hz schedule has two reports
    10 ms apart. Sweep all sample offsets within a report period, starting
    0.1 ms after the event. Each schedule first computes trial RMSEs over
    its reports and then averages them across blocks. Differences are expressed
    in mHz. A single nonfinite sample
    withholds every pair because both schedules require the entire panel.
    """
    if np.ma.isMaskedArray(errors) or np.asarray(errors).dtype.kind not in "iuf":
        raise ValueError("Expected real, unmasked errors")
    values = np.asarray(errors, dtype=np.float64)
    if values.shape != (60, 16, 200):
        raise ValueError("errors must have shape (60, 16, 200)")
    if len(methods) != 16 or len(set(methods)) != 16:
        raise ValueError("methods must contain 16 distinct names")

    complete = bool(np.isfinite(values).all())
    rows: list[dict[str, Any]] = []
    for fps, width in ((50, 200), (100, 100)):
        if complete:
            reports = values.reshape(60, 16, -1, width)
            mean_rmse = np.sqrt(np.mean(reports**2, axis=2)).mean(axis=0)
        for i, j in combinations(range(16), 2):
            row: dict[str, Any] = {
                "case": case,
                "fps": fps,
                "a": methods[i],
                "b": methods[j],
                "status": "ok" if complete else "withheld",
            }
            if complete:
                gap = (mean_rmse[i] - mean_rmse[j]) * 1000
                # A 1e-9 mHz guard suppresses sign changes caused only by
                # floating-point summation at zero and at exactly ±10 mHz.
                gap[np.abs(gap) <= 1e-9] = 0.0
                lo, hi = float(gap.min()), float(gap.max())
                row.update(
                    min_mhz=lo,
                    max_mhz=hi,
                    min_offset_ms=(int(gap.argmin()) + 1) / 10,
                    max_offset_ms=(int(gap.argmax()) + 1) / 10,
                    a_lower=int((gap < 0).sum()),
                    b_lower=int((gap > 0).sum()),
                    reversal=int(lo < 0 < hi),
                    margin10=int(lo < -10 - 1e-9 and hi > 10 + 1e-9),
                )
            else:
                row.update(
                    dict.fromkeys(
                        (
                            "min_mhz",
                            "max_mhz",
                            "min_offset_ms",
                            "max_offset_ms",
                            "a_lower",
                            "b_lower",
                            "reversal",
                            "margin10",
                        ),
                        float("nan"),
                    ),
                )
            rows.append(row)
    return rows
