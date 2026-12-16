"""Run the locked adaptive hybrid calibration and independent holdout study."""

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
from openfreqbench.estimators.hybrid_adaptive import (
    METHODS,
    AdaptiveBandCalibration,
    AdaptiveHybridEstimator,
    estimate_snr_db,
    snr_band,
)
from openfreqbench.estimators.monophasic.f0_pll.srf_pll import SRFPLLEstimator
from openfreqbench.estimators.monophasic.f1_kalman.ekf_freq import EKFFreqEstimator
from openfreqbench.estimators.monophasic.f2_window.fft_peak import FFTPeakEstimator

FS_HZ = 10_000.0
WINDOW_SAMPLES = 5_000
CENTER_TIME_S = 0.74995
OFFSETS_HZ = (-0.8, -0.3, 0.3, 0.8)
CALIBRATION_START = {10: 951001, 20: 952001, 30: 953001}
HOLDOUT_START = {10: 961001, 20: 962001, 30: 963001}


def make_record(
    seed: int,
    snr_db: int,
    offset_hz: float,
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Generate a study record; truth stays in the generator and scorer."""
    rng = np.random.default_rng(seed)
    times = np.arange(10_000, dtype=float) / FS_HZ
    phase = float(rng.uniform(0.0, 2.0 * np.pi))
    signal = np.sin(2.0 * np.pi * (60.0 + offset_hz) * times + phase)
    sigma = math.sqrt(0.5 / 10.0 ** (snr_db / 10.0))
    return times, signal + rng.normal(0.0, sigma, size=times.size)


def _fft_frame(samples: NDArray[np.float64]) -> FrameTrackingEstimate:
    estimator = FFTPeakEstimator(config={"fs": FS_HZ, "window_size": WINDOW_SAMPLES})
    frequency = float(estimator.run(samples)[-1])
    return FrameTrackingEstimate(
        method="FFTPeak",
        available_time_s=0.9999,
        represented_time_s=CENTER_TIME_S,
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
            CENTER_TIME_S,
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
) -> tuple[dict[str, Any], tuple[FrameTrackingEstimate, ...], NDArray[np.float64]]:
    """Measure all three comparators on one shared realization."""
    times, samples = make_record(seed, snr_db, offset_hz)
    truth = 60.0 + offset_hz
    methods: dict[str, Any] = {}
    frames: list[FrameTrackingEstimate] = []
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
                "absolute_error_hz": abs(frame.frequency_hz - truth),
                "failure": None,
            }
        except (ValueError, ArithmeticError) as exc:
            methods[name] = {
                "valid": False,
                "frequency_hz": None,
                "absolute_error_hz": None,
                "failure": f"{type(exc).__name__}: {exc}",
            }
    support = samples[-WINDOW_SAMPLES:]
    estimated_snr = None
    band = None
    snr_failure = None
    if len(frames) == 3:
        try:
            observed = [
                frame.frequency_hz for frame in frames if frame.frequency_hz is not None
            ]
            estimated_snr = estimate_snr_db(support, FS_HZ, float(np.median(observed)))
            band = snr_band(estimated_snr)
        except ValueError as exc:
            snr_failure = str(exc)
    else:
        snr_failure = "incomplete comparator frames"
    return (
        {
            "seed": seed,
            "design_snr_db": snr_db,
            "true_frequency_hz": truth,
            "offset_hz": offset_hz,
            "represented_time_s": CENTER_TIME_S,
            "methods": methods,
            "estimated_snr_db": estimated_snr,
            "band_db": band,
            "snr_failure": snr_failure,
        },
        tuple(frames),
        support,
    )


def fit_bands(records: list[dict[str, Any]]) -> dict[int, AdaptiveBandCalibration]:
    """Fit bias regressions and regularized covariance on calibration records only."""
    bands: dict[int, AdaptiveBandCalibration] = {}
    for band in (10, 20, 30):
        complete = [
            r
            for r in records
            if r["band_db"] == band
            and all(r["methods"][name]["valid"] for name in METHODS)
        ]
        if len(complete) < 12:
            raise ValueError(
                f"band {band} has fewer than 12 complete calibration records",
            )
        frequencies = np.asarray(
            [[r["methods"][m]["frequency_hz"] for m in METHODS] for r in complete],
        )
        truth = np.asarray([r["true_frequency_hz"] for r in complete])
        errors = frequencies - truth[:, None]
        intercept = np.empty(3)
        slope = np.empty(3)
        residuals = np.empty_like(errors)
        for index in range(3):
            design = np.column_stack(
                (np.ones(len(complete)), frequencies[:, index] - 60.0),
            )
            coefficients, *_ = np.linalg.lstsq(design, errors[:, index], rcond=None)
            intercept[index], slope[index] = coefficients
            residuals[:, index] = errors[:, index] - design @ coefficients
        covariance = np.cov(residuals, rowvar=False, ddof=1)
        ridge = 1e-6 * float(np.trace(covariance)) / 3.0
        regularized = (
            0.9 * covariance + 0.1 * np.diag(np.diag(covariance)) + ridge * np.eye(3)
        )
        bands[band] = AdaptiveBandCalibration(intercept, slope, regularized)
    return bands


def _model_json(bands: dict[int, AdaptiveBandCalibration]) -> dict[str, Any]:
    return {
        str(key): {
            "bias_intercept_hz": value.bias_intercept_hz.tolist(),
            "bias_slope": value.bias_slope.tolist(),
            "covariance_hz2": value.covariance_hz2.tolist(),
        }
        for key, value in bands.items()
    }


def score_holdout(
    row: dict[str, Any],
    frames: tuple[FrameTrackingEstimate, ...],
    support: NDArray[np.float64],
    estimator: AdaptiveHybridEstimator,
) -> None:
    """Score a held-out record after inference, keeping failures explicit."""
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
            "weights": dict(zip(METHODS, result.weights, strict=True)),
            "predicted_variance_hz2": result.predicted_variance_hz2,
            "failure": None,
        }
    except ValueError as exc:
        row["blend"] = {
            "valid": False,
            "frequency_hz": None,
            "absolute_error_hz": None,
            "weights": {},
            "failure": str(exc),
        }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Report raw and corrected individual MAEs, blend MAE and coverage."""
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
    blend = [r["blend"]["absolute_error_hz"] for r in rows if r["blend"]["valid"]]
    blend_mae = float(np.mean(blend)) if blend else None
    raw_values = [
        (m["mae_hz"], name) for name, m in methods.items() if m["mae_hz"] is not None
    ]
    corrected_values = [
        (m["corrected_mae_hz"], name)
        for name, m in methods.items()
        if m["corrected_mae_hz"] is not None
    ]
    best_raw = min(raw_values) if raw_values else None
    best_corrected = min(corrected_values) if corrected_values else None

    def gain(best: tuple[float, str] | None) -> float | None:
        return (
            (best[0] - blend_mae) / best[0]
            if best and best[0] > 0 and blend_mae is not None
            else None
        )

    improvement = gain(best_raw)
    complete = len(blend) == len(rows) and all(
        m["failures"] == 0 for m in methods.values()
    )
    return {
        "attempted": len(rows),
        "methods": methods,
        "blend": {
            "successes": len(blend),
            "failures": len(rows) - len(blend),
            "mae_hz": blend_mae,
        },
        "best_raw_method": best_raw[1] if best_raw else None,
        "best_corrected_method": best_corrected[1] if best_corrected else None,
        "gain_vs_best_raw": improvement,
        "gain_vs_best_corrected": gain(best_corrected),
        "meets_target": bool(
            complete and improvement is not None and improvement >= 0.05,
        ),
    }


def run_study(output: Path) -> dict[str, Any]:
    """Execute the locked study without overwriting prior evidence."""
    if output.exists():
        raise FileExistsError(f"refusing to overwrite {output}")
    calibration = [
        measure_record(start + i, snr, OFFSETS_HZ[i % 4])[0]
        for snr, start in CALIBRATION_START.items()
        for i in range(32)
    ]
    result: dict[str, Any] = {
        "protocol": {
            "fs_hz": FS_HZ,
            "window_samples": WINDOW_SAMPLES,
            "represented_time_s": CENTER_TIME_S,
            "offsets_hz": list(OFFSETS_HZ),
            "calibration_seed_starts": CALIBRATION_START,
            "holdout_seed_starts": HOLDOUT_START,
            "records_per_band_per_split": 32,
            "methods": list(METHODS),
            "target_gain": 0.05,
            "covariance_diagonal_shrinkage": 0.1,
            "covariance_ridge_fraction": 1e-6,
        },
        "calibration_records": calibration,
    }
    try:
        bands = fit_bands(calibration)
        estimator = AdaptiveHybridEstimator(bands)
    except ValueError as exc:
        result.update({"status": "calibration_failed", "failure": str(exc)})
    else:
        result["calibration_bands"] = _model_json(bands)
        holdout: dict[str, Any] = {}
        summaries: dict[str, Any] = {}
        for snr, start in HOLDOUT_START.items():
            rows = []
            for i in range(32):
                row, frames, support = measure_record(start + i, snr, OFFSETS_HZ[i % 4])
                score_holdout(row, frames, support, estimator)
                rows.append(row)
            holdout[str(snr)] = rows
            summaries[str(snr)] = summarize(rows)
        result.update(
            {
                "status": "completed",
                "holdout_records": holdout,
                "summaries": summaries,
                "meets_target_all_bands": all(
                    s["meets_target"] for s in summaries.values()
                ),
            },
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    return result


if __name__ == "__main__":
    result = run_study(Path("artifacts/hybrid-adaptive/results.json"))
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
