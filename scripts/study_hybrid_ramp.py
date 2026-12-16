"""Run the registered ramp hybrid study once and retain per-record evidence."""

from __future__ import annotations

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
from openfreqbench.estimators.hybrid_adaptive import METHODS, estimate_snr_db, snr_band
from openfreqbench.estimators.hybrid_ramp import (
    RampBandCalibration,
    RampHybridEstimator,
    observed_rocof,
)
from openfreqbench.estimators.monophasic.f0_pll.srf_pll import SRFPLLEstimator
from openfreqbench.estimators.monophasic.f1_kalman.ekf_freq import EKFFreqEstimator
from openfreqbench.estimators.monophasic.f2_window.fft_peak import FFTPeakEstimator

FS_HZ = 10_000.0
WINDOW_SAMPLES = 5_000
CENTER_S = 0.74995
OFFSETS = (-0.8, -0.3, 0.3, 0.8)
SLOPES = (-2.0, 0.0, 2.0)
CALIBRATION_START = {10: 971001, 20: 972001, 30: 973001}
HOLDOUT_START = {10: 981001, 20: 982001, 30: 983001}


def make_record(
    seed: int,
    snr_db: int,
    offset_hz: float,
    slope_hz_s: float,
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Integrate the linear frequency ramp and add independent Gaussian noise."""
    rng = np.random.default_rng(seed)
    times = np.arange(10_000, dtype=float) / FS_HZ
    phase0 = float(rng.uniform(0.0, 2.0 * np.pi))
    cycles = (60.0 + offset_hz) * times + 0.5 * slope_hz_s * (
        (times - CENTER_S) ** 2 - CENTER_S**2
    )
    sigma = math.sqrt(0.5 / 10.0 ** (snr_db / 10.0))
    return times, np.sin(2.0 * np.pi * cycles + phase0) + rng.normal(
        0,
        sigma,
        times.size,
    )


def _fft_frame(samples: NDArray[np.float64]) -> FrameTrackingEstimate:
    estimator = FFTPeakEstimator(config={"fs": FS_HZ, "window_size": WINDOW_SAMPLES})
    frequency = float(estimator.run(samples)[-1])
    return FrameTrackingEstimate(
        method="FFTPeak",
        available_time_s=0.9999,
        represented_time_s=CENTER_S,
        support_start_s=0.5,
        support_end_s=0.9999,
        availability_age_s=0.24995,
        phasor_v_rms=None,
        frequency_hz=frequency,
        rocof_hz_s=None,
        valid=math.isfinite(frequency),
    )


def _phase_frame(
    estimator: SRFPLLEstimator | EKFFreqEstimator,
    times: NDArray[np.float64],
    samples: NDArray[np.float64],
) -> FrameTrackingEstimate:
    tracker = PhaseFrameTracker(
        estimator,
        fs_hz=FS_HZ,
        window_s=0.5,
        report_rate_hz=2.0,
        voltage_base_v_rms=1.0,
    )
    result = None
    for time, value in zip(times, samples, strict=True):
        frame = tracker.update(float(value), float(time))
        if frame is not None and math.isclose(
            frame.represented_time_s,
            CENTER_S,
            abs_tol=1e-12,
        ):
            result = frame
    if result is None:
        raise ValueError("no frame at the registered center")
    return result


def measure_record(
    seed: int,
    snr_db: int,
    offset_hz: float,
    slope_hz_s: float,
) -> tuple[dict[str, Any], tuple[FrameTrackingEstimate, ...], NDArray[np.float64]]:
    """Measure all comparators on a shared waveform and retain failures."""
    times, samples = make_record(seed, snr_db, offset_hz, slope_hz_s)
    truth = 60.0 + offset_hz
    frames: list[FrameTrackingEstimate] = []
    methods: dict[str, Any] = {}
    for name in METHODS:
        try:
            if name == "FFTPeak":
                frame = _fft_frame(samples)
            elif name == "SRF_PLL":
                frame = _phase_frame(
                    SRFPLLEstimator(config={"fs": FS_HZ}),
                    times,
                    samples,
                )
            else:
                frame = _phase_frame(
                    EKFFreqEstimator(config={"fs": FS_HZ, "q_omega": 1.0, "r": 0.01}),
                    times,
                    samples,
                )
            if (
                not frame.valid
                or frame.frequency_hz is None
                or not math.isfinite(frame.frequency_hz)
            ):
                raise ValueError("invalid frequency frame")
            frames.append(frame)
            methods[name] = {
                "valid": True,
                "frequency_hz": frame.frequency_hz,
                "rocof_hz_s": frame.rocof_hz_s,
                "absolute_error_hz": abs(frame.frequency_hz - truth),
                "failure": None,
            }
        except (ValueError, ArithmeticError) as exc:
            methods[name] = {
                "valid": False,
                "frequency_hz": None,
                "rocof_hz_s": None,
                "absolute_error_hz": None,
                "failure": f"{type(exc).__name__}: {exc}",
            }
    support = samples[-WINDOW_SAMPLES:]
    snr = band = rocof = None
    observation_failure = None
    try:
        if len(frames) != 3:
            raise ValueError("incomplete comparator frames")
        frequencies = [
            frame.frequency_hz for frame in frames if frame.frequency_hz is not None
        ]
        snr = estimate_snr_db(support, FS_HZ, float(np.median(frequencies)))
        band = snr_band(snr)
        rocof = observed_rocof(tuple(frames))
    except ValueError as exc:
        observation_failure = str(exc)
    return (
        {
            "seed": seed,
            "design_snr_db": snr_db,
            "offset_hz": offset_hz,
            "true_frequency_hz": truth,
            "true_slope_hz_s": slope_hz_s,
            "represented_time_s": CENTER_S,
            "estimated_snr_db": snr,
            "band_db": band,
            "observed_rocof_hz_s": rocof,
            "observation_failure": observation_failure,
            "methods": methods,
        },
        tuple(frames),
        support,
    )


def fit_bands(rows: list[dict[str, Any]]) -> dict[int, RampBandCalibration]:
    """Fit paired bias regressions and retain residuals on calibration data."""
    bands: dict[int, RampBandCalibration] = {}
    for band in (10, 20, 30):
        complete = [
            row
            for row in rows
            if row["band_db"] == band
            and row["observation_failure"] is None
            and all(row["methods"][name]["valid"] for name in METHODS)
        ]
        if len(complete) < 12:
            raise ValueError(
                f"band {band} has fewer than 12 complete calibration records",
            )
        frequencies = np.asarray(
            [[r["methods"][m]["frequency_hz"] for m in METHODS] for r in complete],
        )
        truth = np.asarray([r["true_frequency_hz"] for r in complete])
        rocof = np.asarray([r["observed_rocof_hz_s"] for r in complete])
        errors = frequencies - truth[:, None]
        coefficients = np.empty((3, 3))
        residuals = np.empty_like(errors)
        for index in range(3):
            design = np.column_stack(
                (np.ones(len(complete)), frequencies[:, index] - 60.0, rocof),
            )
            beta, *_ = np.linalg.lstsq(design, errors[:, index], rcond=None)
            coefficients[index] = beta
            residuals[:, index] = errors[:, index] - design @ beta
        bands[band] = RampBandCalibration(coefficients, residuals, rocof)
    return bands


def score_holdout(
    row: dict[str, Any],
    frames: tuple[FrameTrackingEstimate, ...],
    support: NDArray[np.float64],
    estimator: RampHybridEstimator,
) -> None:
    """Score after inference, including the uniform control and failures."""
    try:
        result = estimator.estimate(frames, support, FS_HZ)
        truth = float(row["true_frequency_hz"])
        for index, name in enumerate(METHODS):
            corrected = result.corrected_frequencies_hz[index]
            row["methods"][name]["corrected_frequency_hz"] = corrected
            row["methods"][name]["corrected_absolute_error_hz"] = abs(corrected - truth)
        row["blend"] = {
            "valid": True,
            "frequency_hz": result.frequency_hz,
            "absolute_error_hz": abs(result.frequency_hz - truth),
            "uniform_frequency_hz": result.uniform_frequency_hz,
            "uniform_absolute_error_hz": abs(result.uniform_frequency_hz - truth),
            "weights": dict(zip(METHODS, result.weights, strict=True)),
            "predicted_second_moment_hz2": result.predicted_second_moment_hz2,
            "effective_calibration_count": result.effective_calibration_count,
            "failure": None,
        }
    except ValueError as exc:
        row["blend"] = {
            "valid": False,
            "frequency_hz": None,
            "absolute_error_hz": None,
            "uniform_frequency_hz": None,
            "uniform_absolute_error_hz": None,
            "weights": {},
            "failure": str(exc),
        }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize raw, corrected, weighted and uniform MAEs and coverage."""
    methods: dict[str, Any] = {}
    for name in METHODS:
        raw = [
            r["methods"][name]["absolute_error_hz"]
            for r in rows
            if r["methods"][name]["valid"]
        ]
        corrected = [
            r["methods"][name]["corrected_absolute_error_hz"]
            for r in rows
            if "corrected_absolute_error_hz" in r["methods"][name]
        ]
        methods[name] = {
            "successes": len(raw),
            "failures": len(rows) - len(raw),
            "mae_hz": float(np.mean(raw)) if raw else None,
            "corrected_successes": len(corrected),
            "corrected_mae_hz": float(np.mean(corrected)) if corrected else None,
        }
    weighted = [r["blend"]["absolute_error_hz"] for r in rows if r["blend"]["valid"]]
    uniform = [
        r["blend"]["uniform_absolute_error_hz"] for r in rows if r["blend"]["valid"]
    ]
    blend_mae = float(np.mean(weighted)) if weighted else None
    uniform_mae = float(np.mean(uniform)) if uniform else None
    raw_best = min(
        ((m["mae_hz"], n) for n, m in methods.items() if m["mae_hz"] is not None),
        default=None,
    )
    corrected_best = min(
        (
            (m["corrected_mae_hz"], n)
            for n, m in methods.items()
            if m["corrected_mae_hz"] is not None
        ),
        default=None,
    )

    def gain(reference: float | None) -> float | None:
        return (
            (reference - blend_mae) / reference
            if reference and blend_mae is not None
            else None
        )

    raw_gain = gain(raw_best[0] if raw_best else None)
    complete = len(weighted) == len(rows) and all(
        m["failures"] == 0 for m in methods.values()
    )
    return {
        "attempted": len(rows),
        "methods": methods,
        "blend": {
            "successes": len(weighted),
            "failures": len(rows) - len(weighted),
            "mae_hz": blend_mae,
            "uniform_mae_hz": uniform_mae,
        },
        "best_raw_method": raw_best[1] if raw_best else None,
        "best_corrected_method": corrected_best[1] if corrected_best else None,
        "gain_vs_best_raw": raw_gain,
        "gain_vs_best_corrected": gain(corrected_best[0] if corrected_best else None),
        "gain_vs_uniform": gain(uniform_mae),
        "meets_target": bool(complete and raw_gain is not None and raw_gain >= 0.05),
    }


def _cell(index: int) -> tuple[float, float]:
    return OFFSETS[index // 12], SLOPES[(index // 4) % 3]


def run_study(output: Path) -> dict[str, Any]:
    """Run the registered calibration and holdout without overwriting evidence."""
    if output.exists():
        raise FileExistsError(f"refusing to overwrite {output}")
    calibration = [
        measure_record(start + i, snr, *_cell(i))[0]
        for snr, start in CALIBRATION_START.items()
        for i in range(48)
    ]
    result: dict[str, Any] = {
        "protocol": {
            "fs_hz": FS_HZ,
            "window_samples": WINDOW_SAMPLES,
            "center_s": CENTER_S,
            "offsets_hz": list(OFFSETS),
            "slopes_hz_s": list(SLOPES),
            "calibration_seed_starts": CALIBRATION_START,
            "holdout_seed_starts": HOLDOUT_START,
            "records_per_band_per_split": 48,
            "methods": list(METHODS),
            "target_gain": 0.05,
            "rocof_kernel_bandwidth_hz_s": 1.0,
            "diagonal_shrinkage": 0.1,
            "ridge_fraction": 1e-6,
        },
        "calibration_records": calibration,
    }
    try:
        bands = fit_bands(calibration)
        estimator = RampHybridEstimator(bands)
    except ValueError as exc:
        result.update({"status": "calibration_failed", "failure": str(exc)})
    else:
        result["calibration_bands"] = {
            str(key): {
                "bias_coefficients": band.bias_coefficients.tolist(),
                "residuals_hz": band.residuals_hz.tolist(),
                "observed_rocof_hz_s": band.observed_rocof_hz_s.tolist(),
            }
            for key, band in bands.items()
        }
        holdout: dict[str, Any] = {}
        summaries: dict[str, Any] = {}
        for snr, start in HOLDOUT_START.items():
            rows = []
            for i in range(48):
                row, frames, support = measure_record(start + i, snr, *_cell(i))
                score_holdout(row, frames, support, estimator)
                rows.append(row)
            holdout[str(snr)] = rows
            summaries[str(snr)] = {
                "mixed": summarize(rows),
                "by_slope_hz_s": {
                    str(int(slope)): summarize(
                        [r for r in rows if r["true_slope_hz_s"] == slope],
                    )
                    for slope in SLOPES
                },
            }
        result.update(
            {
                "status": "completed",
                "holdout_records": holdout,
                "summaries": summaries,
                "meets_target_all_bands": all(
                    s["mixed"]["meets_target"] for s in summaries.values()
                ),
            },
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    return result


if __name__ == "__main__":
    result = run_study(Path("artifacts/hybrid-ramp/results.json"))
    print(
        json.dumps(
            {
                k: result[k]
                for k in ("status", "summaries", "meets_target_all_bands")
                if k in result
            },
            indent=2,
        ),
    )
