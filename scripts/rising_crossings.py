"""Independent positive-going zero-crossing frequency detector at 10 kHz."""

from __future__ import annotations

import numpy as np

FS = 10_000.0
DT = 1.0 / FS


def rising(
    voltage: np.ndarray,
    window: int = 1,
    refractory: bool = False,
) -> tuple[np.ndarray, np.ndarray, list[dict]]:
    """Return held frequency, update flags and crossing decisions for one record.

    The optional trailing mean has a two-sample group delay at window 5.
    Crossing coordinates refer to the filtered signal's sample clock.
    Rejected crossings do not change the accepted timing anchor.
    """
    if type(window) is not int or window not in (1, 5):
        raise ValueError("window must be 1 or 5")
    if not isinstance(refractory, bool):
        raise ValueError("refractory must be boolean")
    if np.ma.isMaskedArray(voltage) or np.asarray(voltage).dtype.kind not in "fiu":
        raise ValueError("Expected unmasked real samples")
    values = np.asarray(voltage, dtype=np.float64)
    if values.ndim != 1 or not np.all(np.isfinite(values)):
        raise ValueError("voltage must be a finite 1D array")
    n = len(values)
    hz = np.full(n, 60.0, dtype=np.float64)
    fresh = np.zeros(n, dtype=np.bool_)
    events: list[dict] = []
    if n < window:
        return hz, fresh, events
    if window == 5:
        filtered = np.convolve(values, np.ones(5) / 5.0, mode="valid")
        offset = 4
    else:
        filtered = values
        offset = 0

    last_t = None
    last_sample = None
    last_detected = None
    # Iterate over sign events and fill holds in one pass at the end.
    changes = np.flatnonzero((filtered[:-1] <= 0) & (filtered[1:] > 0)) + 1
    for j in changes:
        i = int(j) + offset
        prev, z = filtered[j - 1], filtered[j]
        dv = z - prev
        if abs(dv) > 1e-15:
            tau = min(max(float(-prev / dv), 0.0), 1.0)
            sample = float(i - 1 + tau)
            time = sample * DT
            interval = None if last_sample is None else sample - last_sample
            raw_interval = None if last_detected is None else sample - last_detected
            candidate = None
            decision = "anchor"
            if last_t is not None:
                period = time - last_t
                if period > 1e-12:
                    candidate = 1.0 / period
                # A 1e-9 sample allowance avoids a false rejection at exactly 80 Hz.
                if refractory and interval < 125.0 - 1e-9:
                    decision = "rejected"
                elif candidate is not None:
                    decision = "fresh"
                    hz[i] = candidate
                    fresh[i] = True
                else:
                    decision = "rejected"
            events.append(
                {
                    "index": int(i),
                    "crossing_sample": sample,
                    "interval_samples": interval,
                    "candidate_hz": candidate,
                    "decision": decision,
                    "raw_interval_samples": raw_interval,
                    "previous_accepted_sample": last_sample,
                },
            )
            last_detected = sample
            if decision != "rejected":
                last_t, last_sample = time, sample
    indices = np.maximum.accumulate(np.where(fresh, np.arange(n), 0))
    return hz[indices], fresh, events
