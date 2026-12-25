"""Compare the IpDFT interpolation policies on synthetic inputs for #291."""

from __future__ import annotations

import argparse
import csv
import sys

import numpy as np

from openfreqbench.estimators.registry import EstimatorRegistry

FS_HZ = 10_000.0
SAMPLES = 12_000
WINDOW = 1024
SEED = 291_001
TRIALS = 8
POLICIES = ("legacy-v1", "hann-v1")
OFFSETS_HZ = (-2.7, -0.8, 0.8, 2.7)
SWEEP_WINDOWS = (256, 512, 1024, 2048)
SWEEP_TONES_HZ = np.linspace(45.0, 65.0, 401)
SWEEP_PHASES_RAD = np.arange(16) * np.pi / 8
SWEEP_RECORD_WINDOWS = 4


def cases() -> list[tuple[str, float, tuple[float, ...], float, float]]:
    """Return label, nominal, offsets in Hz, ramp in Hz/s and noise SNR in dB."""
    rows = []
    for nominal in (50.0, 60.0):
        rows += [
            ("clean nominal", nominal, (0.0,), 0.0, np.inf),
            ("clean off-nominal", nominal, OFFSETS_HZ, 0.0, np.inf),
            ("ramp +1 Hz/s", nominal, (0.0,), 1.0, np.inf),
            ("ramp -1 Hz/s", nominal, (0.0,), -1.0, np.inf),
            ("noise 40 dB", nominal, (0.0,), 0.0, 40.0),
            ("noise 20 dB", nominal, (0.0,), 0.0, 20.0),
        ]
    return rows


def compare() -> list[dict[str, object]]:
    """Score both policies on the same inputs, over every sample marked valid."""
    time = np.arange(SAMPLES) / FS_HZ
    rng = np.random.default_rng(SEED)
    rows: list[dict[str, object]] = []
    for label, nominal, offsets, ramp, snr_db in cases():
        errors: dict[str, list[np.ndarray]] = {policy: [] for policy in POLICIES}
        masks: dict[str, list[np.ndarray]] = {policy: [] for policy in POLICIES}
        for offset in offsets:
            for _ in range(TRIALS):
                start = nominal + offset
                cycles = start * time + 0.5 * ramp * time**2
                phase = rng.uniform(0.0, 2.0 * np.pi)
                sigma = np.sqrt(0.5) * 10.0 ** (-snr_db / 20.0)
                voltage = np.sin(2.0 * np.pi * cycles + phase)
                voltage += sigma * rng.standard_normal(SAMPLES)
                for policy in POLICIES:
                    estimator = EstimatorRegistry.get("IpDFT")(
                        config={
                            "fs": FS_HZ,
                            "window_size": WINDOW,
                            "interpolation_policy": policy,
                        },
                    )
                    estimate, valid = estimator.run_with_mask(voltage)
                    errors[policy].append((estimate - start - ramp * time)[valid])
                    masks[policy].append(valid)
        if not np.array_equal(masks[POLICIES[0]], masks[POLICIES[1]]):
            raise RuntimeError(f"The policies have different masks for {label}")
        for policy in POLICIES:
            error = np.concatenate(errors[policy])
            rows.append(
                {
                    "case": label,
                    "nominal_hz": nominal,
                    "policy": policy,
                    "trials": len(errors[policy]),
                    "coverage": f"{np.mean(masks[policy]):.4f}",
                    "mean_error_hz": f"{np.mean(error):.5f}",
                    "rmse_hz": f"{np.sqrt(np.mean(error**2)):.5f}",
                    "max_abs_error_hz": f"{np.max(np.abs(error)):.5f}",
                },
            )
    return rows


def sweep() -> list[dict[str, object]]:
    """Return the largest clean-tone error per window length and policy.

    Each record holds SWEEP_RECORD_WINDOWS windows. Its frames are cut on the
    estimator's hop grid and passed to the estimator's own frame calculation,
    which gives the same values as streaming the record sample by sample.
    """
    rows: list[dict[str, object]] = []
    for window in SWEEP_WINDOWS:
        samples = SWEEP_RECORD_WINDOWS * window
        starts = np.arange(0, samples - window + 1, window // 2)
        index = starts[:, None] + np.arange(window)
        for policy in POLICIES:
            estimator = EstimatorRegistry.get("IpDFT")(
                config={
                    "fs": FS_HZ,
                    "window_size": window,
                    "interpolation_policy": policy,
                },
            )
            worst = (0.0, 0.0, 0.0)
            for tone in SWEEP_TONES_HZ:
                cycles = tone * np.arange(samples) / FS_HZ
                for phase in SWEEP_PHASES_RAD:
                    voltage = np.sin(2.0 * np.pi * cycles + phase)
                    for frame in voltage[index] * np.hanning(window):
                        error = abs(estimator._ipdft_frame(frame, FS_HZ) - tone)
                        worst = max(worst, (error, tone, phase))
            rows.append(
                {
                    "window_samples": window,
                    "policy": policy,
                    "record_samples": samples,
                    "frames_per_record": starts.size,
                    "tones": SWEEP_TONES_HZ.size,
                    "phases": SWEEP_PHASES_RAD.size,
                    "max_abs_error_hz": f"{worst[0]:.5f}",
                    "worst_tone_hz": f"{worst[1]:.2f}",
                    "worst_phase_rad": f"{worst[2]:.5f}",
                },
            )
    return rows


def main() -> None:
    """Write the selected table as CSV to a file or standard output."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", help="CSV path, standard output by default")
    parser.add_argument(
        "--sweep",
        action="store_true",
        help="write the window sweep instead of the paired comparison",
    )
    args = parser.parse_args()
    rows = sweep() if args.sweep else compare()
    if args.output:
        with open(args.output, "w", encoding="utf-8", newline="") as stream:
            _write(stream, rows)
    else:
        _write(sys.stdout, rows)


def _write(stream, rows: list[dict[str, object]]) -> None:
    writer = csv.DictWriter(stream, list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)


if __name__ == "__main__":
    main()
