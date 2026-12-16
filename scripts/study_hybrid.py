"""Run the preregistered synthetic hybrid-frequency study once."""

from __future__ import annotations

from collections.abc import Mapping
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from openfreqbench.estimators.frame_tracking import (
    FrameTrackingEstimate,
    PhaseFrameTracker,
)
from openfreqbench.estimators.frame_tracking_hybrid import (
    CalibratedFrequencyCandidate,
    HybridFrequencyEstimate,
    blend_calibrated_frequencies,
)
from openfreqbench.estimators.monophasic.f0_pll.srf_pll import SRFPLLEstimator
from openfreqbench.estimators.monophasic.f1_kalman.ekf_freq import EKFFreqEstimator
from openfreqbench.estimators.monophasic.f2_window.fft_peak import FFTPeakEstimator

FS_HZ = 10_000.0
DURATION_S = 1.0
WINDOW_S = 0.5
WINDOW_SAMPLES = 5_000
REPORT_RATE_HZ = 2.0
TRUE_FREQUENCY_HZ = 60.0
CENTER_TIME_S = (5_000 + 9_999) / (2.0 * FS_HZ)
METHODS = ("FFTPeak", "SRF_PLL", "EKF_Freq")
CALIBRATION_SEEDS = tuple(range(931_001, 931_013))
EVALUATION = {
    10.0: tuple(range(932_001, 932_009)),
    20.0: tuple(range(933_001, 933_009)),
    30.0: tuple(range(934_001, 934_009)),
}


def frequency_mae(
    records: list[dict[str, Any]],
) -> dict[str, dict[str, float | int | None]]:
    """Summarize absolute frequency errors without imputing failed estimates."""
    names = sorted({name for record in records for name in record["methods"]})
    summary: dict[str, dict[str, float | int | None]] = {}
    for name in names:
        attempted = len(records)
        errors = [
            float(record["methods"][name]["absolute_error_hz"])
            for record in records
            if record["methods"].get(name, {}).get("valid", False)
        ]
        summary[name] = {
            "attempted": attempted,
            "successes": len(errors),
            "failures": attempted - len(errors),
            "mae_hz": float(np.mean(errors)) if errors else None,
        }
    return summary


def improvement_vs_best(
    mae_by_method: Mapping[str, float | None],
    blend_mae: float | None,
) -> float | None:
    """Return relative MAE reduction versus the best available individual."""
    individual = [
        value
        for name, value in mae_by_method.items()
        if name != "blend" and value is not None
    ]
    if not individual or blend_mae is None or min(individual) <= 0:
        return None
    return float((min(individual) - blend_mae) / min(individual))


def make_signal(
    seed: int,
    snr_db: float,
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Return an independently seeded unit-peak 60 Hz sine plus AWGN."""
    rng = np.random.default_rng(seed)
    times = np.arange(int(FS_HZ * DURATION_S), dtype=float) / FS_HZ
    phase_rad = float(rng.uniform(0.0, 2.0 * np.pi))
    signal = np.sin(2.0 * np.pi * TRUE_FREQUENCY_HZ * times + phase_rad)
    noise_sigma = math.sqrt(0.5 / 10.0 ** (snr_db / 10.0))
    return times, signal + rng.normal(0.0, noise_sigma, size=times.size)


def estimate_fft(samples: NDArray[np.float64]) -> FrameTrackingEstimate | None:
    estimator = FFTPeakEstimator(config={"fs": FS_HZ, "window_size": WINDOW_SAMPLES})
    output = estimator.run(samples)
    value = float(output[-1])
    return FrameTrackingEstimate(
        method="FFTPeak",
        available_time_s=(len(samples) - 1) / FS_HZ,
        represented_time_s=CENTER_TIME_S,
        support_start_s=(len(samples) - WINDOW_SAMPLES) / FS_HZ,
        support_end_s=(len(samples) - 1) / FS_HZ,
        availability_age_s=(len(samples) - 1) / FS_HZ - CENTER_TIME_S,
        phasor_v_rms=None,
        frequency_hz=value,
        rocof_hz_s=None,
        valid=math.isfinite(value),
    )


def estimate_phase_tracker(
    estimator: SRFPLLEstimator | EKFFreqEstimator,
    samples: NDArray[np.float64],
    times: NDArray[np.float64],
) -> FrameTrackingEstimate | None:
    tracker = PhaseFrameTracker(
        estimator,
        fs_hz=FS_HZ,
        window_s=WINDOW_S,
        report_rate_hz=REPORT_RATE_HZ,
        voltage_base_v_rms=1.0,
    )
    frames = [
        frame
        for value, timestamp in zip(samples, times, strict=True)
        if (frame := tracker.update(float(value), float(timestamp))) is not None
        and math.isclose(
            frame.represented_time_s,
            CENTER_TIME_S,
            rel_tol=0.0,
            abs_tol=1e-12,
        )
    ]
    return frames[-1] if frames else None


def record_estimates(seed: int, snr_db: float) -> dict[str, Any]:
    times, samples = make_signal(seed, snr_db)
    frames: dict[str, FrameTrackingEstimate | None] = {
        "FFTPeak": estimate_fft(samples),
        "SRF_PLL": estimate_phase_tracker(
            SRFPLLEstimator(config={"fs": FS_HZ}),
            samples,
            times,
        ),
        "EKF_Freq": estimate_phase_tracker(
            EKFFreqEstimator(config={"fs": FS_HZ, "q_omega": 1.0, "r": 0.01}),
            samples,
            times,
        ),
    }
    methods: dict[str, dict[str, Any]] = {}
    for name, frame in frames.items():
        estimate = (
            frame.frequency_hz
            if frame is not None
            and frame.valid
            and frame.frequency_hz is not None
            and math.isfinite(frame.frequency_hz)
            else None
        )
        error = (
            abs(float(estimate) - TRUE_FREQUENCY_HZ) if estimate is not None else None
        )
        methods[name] = {
            "valid": estimate is not None and math.isfinite(float(estimate)),
            "frequency_hz": float(estimate) if estimate is not None else None,
            "absolute_error_hz": error,
            "failure": (
                None if estimate is not None else "no valid frame at common center"
            ),
            "represented_time_s": (
                frame.represented_time_s if frame is not None else None
            ),
        }
    return {
        "seed": seed,
        "snr_db": snr_db,
        "center_time_s": CENTER_TIME_S,
        "methods": methods,
    }


def calibration_variances(
    records: list[dict[str, Any]],
) -> dict[str, dict[str, float | int | None]]:
    result: dict[str, dict[str, float | int | None]] = {}
    for name in METHODS:
        errors = [
            float(record["methods"][name]["frequency_hz"]) - TRUE_FREQUENCY_HZ
            for record in records
            if record["methods"][name]["valid"]
        ]
        variance = float(np.mean(np.square(errors))) if len(errors) >= 2 else None
        result[name] = {
            "attempted": len(records),
            "successes": len(errors),
            "failures": len(records) - len(errors),
            "variance_at_reference_snr_hz2": (
                variance if variance and variance > 0 else None
            ),
        }
    return result


def apply_blend(
    record: dict[str, Any],
    variances: dict[str, dict[str, float | int | None]],
) -> HybridFrequencyEstimate | None:
    candidates = []
    for name in METHODS:
        method_result = record["methods"][name]
        variance = variances[name]["variance_at_reference_snr_hz2"]
        if method_result["valid"] and variance is not None:
            candidates.append(
                CalibratedFrequencyCandidate(
                    method=name,
                    frequency_hz=float(method_result["frequency_hz"]),
                    variance_at_reference_snr_hz2=float(variance),
                    snr_db=float(record["snr_db"]),
                    time_s=float(record["center_time_s"]),
                ),
            )
    return blend_calibrated_frequencies(tuple(candidates)) if candidates else None


def add_blend_result(
    record: dict[str, Any],
    variances: dict[str, dict[str, float | int | None]],
) -> None:
    result = apply_blend(record, variances)
    estimate = result.frequency_hz if result is not None and result.valid else None
    record["methods"]["blend"] = {
        "valid": estimate is not None,
        "frequency_hz": estimate,
        "absolute_error_hz": (
            abs(estimate - TRUE_FREQUENCY_HZ) if estimate is not None else None
        ),
        "failure": None if estimate is not None else "no calibrated valid candidates",
        "weights": result.method_weights if result is not None else {},
    }


def run_study(output_path: Path) -> dict[str, Any]:
    """Run once and persist all record-level results without raw traces."""
    if output_path.exists():
        raise FileExistsError(f"Refusing to overwrite existing result: {output_path}")
    calibration_records = [record_estimates(seed, 20.0) for seed in CALIBRATION_SEEDS]
    variances = calibration_variances(calibration_records)
    evaluation_records: dict[str, list[dict[str, Any]]] = {}
    summaries: dict[str, Any] = {}
    for snr_db, seeds in EVALUATION.items():
        records = [record_estimates(seed, snr_db) for seed in seeds]
        for record in records:
            add_blend_result(record, variances)
        evaluation_records[str(int(snr_db))] = records
        method_summary = frequency_mae(records)
        mae = {name: values["mae_hz"] for name, values in method_summary.items()}
        individual_mae = {
            name: float(value)
            for name, value in mae.items()
            if name in METHODS and isinstance(value, int | float)
        }
        blend_mae_value = mae.get("blend")
        blend_mae = (
            float(blend_mae_value) if isinstance(blend_mae_value, int | float) else None
        )
        improvement = improvement_vs_best(individual_mae, blend_mae)
        summaries[str(int(snr_db))] = {
            "methods": method_summary,
            "best_individual_method": min(
                individual_mae,
                key=individual_mae.__getitem__,
                default=None,
            ),
            "blend_improvement_vs_best_individual": improvement,
            "meets_five_percent_target": bool(
                improvement is not None and improvement >= 0.05,
            ),
        }
    result: dict[str, Any] = {
        "protocol": {
            "fs_hz": FS_HZ,
            "duration_s": DURATION_S,
            "window_s": WINDOW_S,
            "window_samples": WINDOW_SAMPLES,
            "center_time_s": CENTER_TIME_S,
            "true_frequency_hz": TRUE_FREQUENCY_HZ,
            "signal_peak_amplitude_v": 1.0,
            "signal_rms_power_v2": 0.5,
            "noise_model": "independent zero-mean Gaussian voltage noise",
            "noise_sigma_v": {
                str(int(snr)): math.sqrt(0.5 / 10.0 ** (snr / 10.0))
                for snr in (10.0, 20.0, 30.0)
            },
            "phase_model": "independent uniform phase in [0, 2*pi) per record",
            "random_generator": "numpy.default_rng(seed); phase draw precedes noise draws",
            "calibration_snr_db": 20.0,
            "calibration_seeds": list(CALIBRATION_SEEDS),
            "evaluation_seeds": {
                str(int(snr)): list(seeds) for snr, seeds in EVALUATION.items()
            },
            "snr_is_shared_and_cancels_from_relative_weights": True,
        },
        "calibration": {"method_variances": variances, "records": calibration_records},
        "evaluation": {
            "aggregates": summaries,
            "records_by_snr_db": evaluation_records,
        },
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(result, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    return result


if __name__ == "__main__":
    destination = Path("artifacts/hybrid-study/results.json")
    study = run_study(destination)
    print(json.dumps(study["evaluation"]["aggregates"], indent=2))
    print(f"Saved study results to {destination}")
