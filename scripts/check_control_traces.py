"""Independent analytical ZCD check and separate exploratory gain test for 224-v1."""

import argparse
import json
from pathlib import Path

import numpy as np

from openfreqbench.estimators.monophasic.f0_pll.sogi_pll import SOGIPllEstimator

FS = 10_000
N = 4001
F = 59.3
PHASE = 0.37
NOMINAL = 60.0
ATOL_HZ = 1e-10


def predict(window: int = 5) -> tuple[dict, dict]:
    time = np.arange(N) / FS
    voltage = np.cos(2 * np.pi * F * time + PHASE)
    # Exact zeros occur at phase pi/2 + k*pi. Odd k are rising.
    k = np.arange(int(np.ceil(2 * F * time[-1])) + 1)
    zeros = FS * (0.25 + 0.5 * k - PHASE / (2 * np.pi)) / F
    zeros = zeros[(zeros > 0) & (zeros < N - 1)]
    left = np.floor(zeros).astype(int)
    right = left + 1
    if not np.all(voltage[left] * voltage[right] < 0):
        raise ValueError("Expected strict brackets around all analytical zeros")
    # The zero of the secant is the barycentre of its two sample positions,
    # weighted by the opposite endpoint's absolute voltage.
    a, b = np.abs(voltage[left]), np.abs(voltage[right])
    roots = (b * left + a * right) / (a + b)

    # An odd, trailing boxcar on a single cosine gives a positive constant
    # gain (cancels from the barycentre here) and this integer delay.
    delay = (window - 1) // 2
    detected = right + delay
    rising = right[1::2]
    if detected[0] < window or detected[-1] >= N:
        raise ValueError("Boxcar delay or startup truncates the assumed brackets")

    def held(events, hz):
        # At each sample count completed intervals, including the current one.
        index = np.searchsorted(events[1:], np.arange(N), side="right")
        return np.r_[NOMINAL, hz][index]

    full_cycle = FS / np.diff(roots[1::2])
    half_cycle = (FS / 2) / np.diff(roots)
    if not np.all((half_cycle > 40) & (half_cycle < 80)):
        raise ValueError("This fixture must not exercise frequency rejection")
    p03 = held(rising, full_cycle)
    registry = held(detected, half_cycle)
    # Validity counts full windows and requires one sign change. The
    # nominal fallback is already in range before a period is available.
    latency = int(delay + FS / (4 * NOMINAL))
    first_valid = max(int(detected[0]), window - 1 + latency)
    valid = np.arange(N) >= first_valid
    divergence = int(np.flatnonzero(np.abs(p03 - registry) > ATOL_HZ)[0])
    result = {
        "window": window,
        "samples": N,
        "p03_first_two_rising_indices": rising[:2].tolist(),
        "registry_first_two_crossing_indices": detected[:2].tolist(),
        "p03_first_estimate_hz": float(full_cycle[0]),
        "registry_first_estimate_hz": float(half_cycle[0]),
        "registry_first_valid_index": first_valid,
        "first_difference_index": divergence,
        "first_difference_time_s": float(time[divergence]),
        "first_difference_abs_hz": float(abs(p03[divergence] - registry[divergence])),
    }
    return result, dict(
        time_s=time,
        voltage_pu=voltage,
        p03_hz=p03,
        registry_hz=registry,
        registry_valid=valid,
    )


def verify(folder: Path, expected: dict) -> dict:
    path = folder / "traces" / "zcd-off_nominal.npz"
    tolerances = dict(
        time_s=1e-16,
        voltage_pu=1e-13,
        p03_hz=ATOL_HZ,
        registry_hz=ATOL_HZ,
    )
    errors = {}
    with np.load(path, allow_pickle=False) as trace:
        for key, values in expected.items():
            observed = trace[key]
            if observed.shape != (N,):
                raise ValueError(f"{key}: expected ({N},), got {observed.shape}")
            if key == "registry_valid":
                np.testing.assert_array_equal(observed, values, err_msg=key)
            else:
                np.testing.assert_allclose(
                    observed,
                    values,
                    rtol=0,
                    atol=tolerances[key],
                    equal_nan=False,
                    err_msg=key,
                )
                errors[key] = float(np.max(np.abs(observed - values)))
    return dict(max_absolute_errors=errors, registry_valid_exact=True)


def gain_probe(folder: Path) -> dict:
    """Only rerun SOGI-PLL with the pinned P03 gain, outside the default matrix."""
    report = json.loads((folder / "audit.json").read_bytes())
    gain = report["historical"]["sogi_pll"]["defaults"]["k_sogi"]
    if report["profile"] != "224-v1" or gain != 1.414:
        raise ValueError("Unexpected diagnostic settings")
    peaks = {}
    model = SOGIPllEstimator(config={"k_sogi": gain})
    for case in (
        "nominal",
        "off_nominal",
        "ramp_up",
        "ramp_down",
        "phase_step",
        "sag",
        "composite",
    ):
        with np.load(
            folder / "traces" / f"sogi_pll-{case}.npz",
            allow_pickle=False,
        ) as evidence:
            model.reset()
            time, voltage = evidence["time_s"], evidence["voltage_pu"]
            values = [
                model.update(float(v), float(t))
                for v, t in zip(voltage, time, strict=True)
            ]
            hz = np.array([s.frequency_hz for s in values])
            reference = evidence["p03_hz"]
            if hz.shape != (N,) or reference.shape != (N,) or not np.isfinite(hz).all():
                raise ValueError("Bad gain-probe record")
            np.testing.assert_array_equal(
                [s.valid for s in values],
                evidence["registry_valid"],
            )
            np.testing.assert_allclose(
                hz,
                reference,
                atol=1e-8,
                rtol=0,
                equal_nan=False,
            )
            peaks[case] = float(np.abs(hz - reference).max())
    return dict(
        k_sogi=gain,
        max_abs_hz=peaks,
        samples_per_case=N,
        local_latency_samples=model.structural_latency_samples(),
        p03_latency_samples=report["pairs"]["sogi_pll"]["p03"][
            "declared_latency_samples"
        ],
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    result, expected = predict()
    result.update(verify(folder, expected))
    print(
        json.dumps(
            dict(zcd=result, exploratory_sogi_pll=gain_probe(folder)),
            indent=2,
            allow_nan=False,
        ),
    )


if __name__ == "__main__":
    main()
