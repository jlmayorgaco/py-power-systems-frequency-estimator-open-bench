"""Independent crossing reconstruction for the 224-v1 ZCD comparison."""

import numpy as np

FS = 10_000
NOMINAL = 60.0
WINDOW = 5
ATOL_HZ = 1e-8
# First rising nominal crossing after sample 2000 is detected at 2116.
CHATTER_INDEX = 2117


def chatter(voltage: np.ndarray) -> np.ndarray:
    """Reverse one sample just after the nominal rising crossing."""
    result = np.asarray(voltage, dtype=float).copy()
    if result.ndim != 1 or len(result) <= CHATTER_INDEX:
        raise ValueError("Expected a voltage vector containing the chatter sample")
    result[CHATTER_INDEX] *= -1
    return result


def _events(voltage: np.ndarray, registry: bool) -> tuple[list, np.ndarray, np.ndarray]:
    """Reconstruct crossing times in sample units and output state independently."""
    n = len(voltage)
    hz = np.full(n, NOMINAL)
    states = np.zeros(n, dtype=int)  # 0 initialization, 1 retained, 2 fresh
    events = []
    previous = 0.0
    last_cross = None
    held = NOMINAL
    state = 0
    for i in range(n):
        if registry:
            if i < WINDOW - 1:
                continue
            current = float(sum(voltage[i - WINDOW + 1 : i + 1]) / WINDOW)
            crossing = i >= WINDOW and (current >= 0) != (previous >= 0)
            denom = abs(previous) + abs(current)
            fraction = abs(previous) / denom if denom > 1e-9 else 0.5
        else:
            current = float(voltage[i])
            crossing = (
                i > 0 and previous <= 0 < current and abs(current - previous) > 1e-15
            )
            fraction = (
                float(np.clip(-previous / (current - previous), 0, 1))
                if crossing
                else 0.0
            )
        if crossing:
            cross = i - 1 + fraction
            interval = None if last_cross is None else cross - last_cross
            candidate = None
            accepted = False
            if interval is not None and interval > (1e-9 if registry else 1e-8):
                candidate = FS / ((2 if registry else 1) * interval)
                accepted = not registry or 40 < candidate < 80
                if accepted:
                    held = candidate
                    state = 2
            if not accepted and state == 2:
                state = 1
            events.append(
                dict(
                    index=i,
                    crossing_sample=float(cross),
                    interval_samples=interval,
                    candidate_hz=candidate,
                    accepted=accepted,
                ),
            )
            last_cross = cross
        elif state == 2:
            state = 1
        hz[i] = held
        states[i] = state
        previous = current
    return events, hz, states


def diagnose_zcd(
    voltage: np.ndarray,
    p03_hz: np.ndarray,
    registry_hz: np.ndarray,
    registry_valid: np.ndarray,
) -> dict:
    """Report reconstructed intervals, holds and agreement with delivered outputs.

    No explicit refractory period exists in either implementation. P03 uses
    rising crossings only. The registry uses both signs after a trailing
    five-sample average and rejects half-period estimates outside (40, 80).
    """
    voltage = np.asarray(voltage, dtype=float)
    p03_hz = np.asarray(p03_hz, dtype=float)
    registry_hz = np.asarray(registry_hz, dtype=float)
    registry_valid = np.asarray(registry_valid, dtype=bool)
    if voltage.ndim != 1 or any(
        x.shape != voltage.shape for x in (p03_hz, registry_hz, registry_valid)
    ):
        raise ValueError("Expected equal one-dimensional vectors")
    if not np.isfinite(voltage).all():
        raise ValueError("Voltage must be finite")
    result = {
        "refractory_samples": None,
        "sample_rate_hz": FS,
        "registry_window": WINDOW,
    }
    for name, is_registry, observed in (
        ("p03", False, p03_hz),
        ("registry", True, registry_hz),
    ):
        events, reconstructed, states = _events(voltage, is_registry)
        mismatch = ~np.isfinite(observed) | (np.abs(observed - reconstructed) > ATOL_HZ)
        first = next((e["index"] for e in events if e["accepted"]), None)
        result[name] = dict(
            events=events,
            first_fresh_index=first,
            initialization_samples=int((states == 0).sum()),
            retained_samples=int((states == 1).sum()),
            fresh_samples=int((states == 2).sum()),
            rejected_intervals=sum(
                e["interval_samples"] is not None and not e["accepted"] for e in events
            ),
            output_mismatch_samples=int(mismatch.sum()),
        )
        if is_registry:
            # _total_samples starts when the moving average first fills.
            count = np.maximum(0, np.arange(len(voltage)) - WINDOW + 2)
            seen = np.zeros(len(voltage), dtype=bool)
            if events:
                seen[events[0]["index"] :] = True
            valid = (
                seen
                & (count > int((WINDOW - 1) / 2 + FS / (4 * NOMINAL)))
                & (reconstructed >= 40)
                & (reconstructed <= 80)
            )
            result[name]["validity_mismatch_samples"] = int(
                (valid != registry_valid).sum(),
            )
    joint = np.isfinite(p03_hz) & np.isfinite(registry_hz)
    diff = joint & (np.abs(p03_hz - registry_hz) > ATOL_HZ)
    indices = np.flatnonzero(diff)
    result["numeric_difference_samples"] = int(diff.sum())
    result["first_difference_index"] = int(indices[0]) if indices.size else None
    result["finite_mismatch_samples"] = int(
        (np.isfinite(p03_hz) ^ np.isfinite(registry_hz)).sum(),
    )
    return result
