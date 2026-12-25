"""Report coverage next to error for the two validity policies of #304.

Both policies run on the same samples. They must deliver the same frequencies
and the "in-band-v1" mask must be contained in the "legacy-v1" mask, otherwise
the script stops. Coverage divides by every planned sample. Following #209, a
row whose shared valid support covers less than 95 % is marked "withheld".

``--identity REV`` instead checks that the default outputs of the working tree
equal, bit for bit, those of the four source files at a Git revision.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
import csv
from pathlib import Path
import subprocess
from types import ModuleType
from typing import Any

import numpy as np
from scripts import ipdft291

from openfreqbench.estimators.common.base import BaseEstimator
from openfreqbench.estimators.registry import EstimatorRegistry

FS = 10_000.0
SAMPLES = 20_000
SETTLE = 5_000
SHARED_SUPPORT = 0.95
POLICIES = ("legacy-v1", "in-band-v1")
BASELINE = "bd6b1f3529fa127fed0c364cc13c0747c9ba9741"
ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    "IpDFT": ("f2_window/ipdft.py", "IpDFTEstimator"),
    "FFTPeak": ("f2_window/fft_peak.py", "FFTPeakEstimator"),
    "RDFT": ("f3_recursive/rdft.py", "RDFTEstimator"),
    "WLS": ("f3_recursive/windowed_ls.py", "WindowedLeastSquaresEstimator"),
}
CORRECTIONS: dict[str, dict[str, Any]] = {
    "IpDFT": {"interpolation_policy": "hann-v1"},
    "FFTPeak": {"interpolation_policy": "hann-three-point-v1"},
    "RDFT": {"window_policy": "nominal-cycles-v1"},
    "WLS": {"criterion_policy": "real-ls-v1"},
}
OFFSETS_HZ = (0.0, 1.0, -2.7, 2.7)
SHORT_WINDOWS = {
    "IpDFT": (128, 256, 512),
    "FFTPeak": (64, 128, 256),
    "RDFT": (64, 128),
    "WLS": (64, 128, 256),
}
ABSENT = ("silence", "constant", "noise only")
OUTSIDE_HZ = (20.0, 30.0, 39.0, 85.0, 100.0, 120.0, 300.0)
EDGES_HZ = (40.5, 41.0, 42.0, 44.0, 46.0, 48.0, 72.0, 74.0, 76.0, 78.0, 79.0, 79.5)
GAP = (8_000, 11_000)

Trace = tuple[np.ndarray[Any, Any], np.ndarray[Any, Any]]
Row = dict[str, Any]


def tone(frequency_hz: float) -> np.ndarray[Any, Any]:
    """Return the unit sine used in #294."""
    return np.sin(2 * np.pi * frequency_hz * np.arange(1, SAMPLES + 1) / FS)


def absent(kind: str) -> np.ndarray[Any, Any]:
    """Return an input without any tone."""
    if kind == "silence":
        return np.zeros(SAMPLES)
    if kind == "constant":
        return np.ones(SAMPLES)
    return np.random.default_rng(304).normal(size=SAMPLES)


def settings(method: str, nominal_hz: float, config: Row) -> Row:
    """Return the full configuration. Only RDFT takes the nominal frequency."""
    nominal = {"nominal_hz": nominal_hz} if method == "RDFT" else {}
    return {"fs": FS, **nominal, **config}


def stream(estimator: BaseEstimator, voltage: np.ndarray[Any, Any]) -> Trace:
    """Return the delivered frequency and mask, one ``update`` per sample."""
    outputs = [estimator.update(float(v), i / FS) for i, v in enumerate(voltage)]
    return (
        np.array([o.frequency_hz for o in outputs]),
        np.array([o.valid for o in outputs], dtype=bool),
    )


def both(
    method: str,
    nominal_hz: float,
    config: Row,
    voltage: np.ndarray[Any, Any],
) -> tuple[np.ndarray[Any, Any], dict[str, np.ndarray[Any, Any]]]:
    """Return the shared frequency trace and the mask of each policy."""
    base = settings(method, nominal_hz, config)
    traces = [
        stream(
            EstimatorRegistry.build(method, config={**base, "validity_policy": policy}),
            voltage,
        )
        for policy in POLICIES
    ]
    (legacy_hz, legacy), (strict_hz, strict) = traces
    if not np.array_equal(legacy_hz, strict_hz):
        raise RuntimeError(f"{method}: the policies deliver different frequencies")
    if np.any(strict & ~legacy):
        raise RuntimeError(f"{method}: in-band-v1 adds samples to the legacy mask")
    return legacy_hz, dict(zip(POLICIES, (legacy, strict), strict=True))


def rmse(error: np.ndarray[Any, Any]) -> float | None:
    """Return the RMSE, or None without samples or reference."""
    return float(np.sqrt(np.mean(error**2))) if np.isfinite(error).any() else None


def describe(config: Row) -> str:
    return ";".join(f"{k}={v}" for k, v in config.items()) or "default"


def score(
    method: str,
    config: Row,
    nominal_hz: float,
    fixture: str,
    parts: list[tuple[np.ndarray[Any, Any], np.ndarray[Any, Any]]],
    start: int = SETTLE,
    stop: int = SAMPLES,
) -> Row:
    """Score (voltage, reference) records on each policy's own and shared support."""
    errors, masks = [], {policy: [] for policy in POLICIES}
    for voltage, reference in parts:
        hz, mask = both(method, nominal_hz, config, voltage)
        errors.append((hz - reference)[start:stop])
        for policy in POLICIES:
            masks[policy].append(mask[policy][start:stop])
    error = np.concatenate(errors)
    legacy, strict = (np.concatenate(masks[policy]) for policy in POLICIES)
    shared = legacy & strict
    return {
        "fixture": fixture,
        "nominal_hz": nominal_hz,
        "method": method,
        "options": describe(config),
        "planned_samples": error.size,
        "coverage_legacy": float(np.mean(legacy)),
        "rmse_legacy_hz": rmse(error[legacy]),
        "coverage_in_band": float(np.mean(strict)),
        "rmse_in_band_hz": rmse(error[strict]),
        "coverage_shared": float(np.mean(shared)),
        "rmse_shared_hz": rmse(error[shared]),
        "comparison": "eligible" if np.mean(shared) >= SHARED_SUPPORT else "withheld",
    }


def fixtures() -> list[Row]:
    """Return the #294 tones and short windows plus inputs without an in-band tone."""
    rows = []

    def add(method: str, config: Row, nominal: float, hz: float, label: str) -> None:
        part = (tone(hz), np.full(SAMPLES, hz))
        rows.append(score(method, config, nominal, label, [part]))

    for method, correction in CORRECTIONS.items():
        for config in ({}, correction):
            for nominal in (50.0, 60.0):
                for offset in OFFSETS_HZ:
                    add(method, config, nominal, nominal + offset, f"tone {offset:+g}")
                if "window_policy" in config:
                    continue  # this policy ignores window_size
                for window in SHORT_WINDOWS[method]:
                    short = {"window_size": window, **config}
                    add(method, short, nominal, nominal, "short window")
            for hz in OUTSIDE_HZ:
                add(method, config, 60.0, hz, f"outside {hz:g} Hz")
            for kind in ABSENT:
                part = (absent(kind), np.full(SAMPLES, np.nan))
                rows.append(score(method, config, 60.0, kind, [part]))
    startup = {"window_size": 128, "hop_size": 256}
    part = (tone(50.0), np.full(SAMPLES, 50.0))
    rows.append(score("WLS", startup, 50.0, "first 1000 samples", [part], 0, 1000))
    return rows


def ipdft_fixtures() -> list[Row]:
    """Repeat the #291 records, drawn in the same order from the same seed.

    As in #291, the planned samples include the 1023 of the first window.
    """
    time = np.arange(ipdft291.SAMPLES) / FS
    rng = np.random.default_rng(ipdft291.SEED)
    rows = []
    for label, nominal, offsets, ramp, snr_db in ipdft291.cases():
        parts = []
        for offset in offsets:
            for _ in range(ipdft291.TRIALS):
                first = nominal + offset
                cycles = first * time + 0.5 * ramp * time**2
                phase = rng.uniform(0.0, 2.0 * np.pi)
                sigma = np.sqrt(0.5) * 10.0 ** (-snr_db / 20.0)
                voltage = np.sin(2.0 * np.pi * cycles + phase)
                voltage += sigma * rng.standard_normal(time.size)
                parts.append((voltage, first + ramp * time))
        for config in ({}, CORRECTIONS["IpDFT"]):
            rows.append(
                score("IpDFT", config, nominal, label, parts, 0, time.size),
            )
    return rows


def edges() -> list[Row]:
    """Return tones that lie in the band but close to its limits."""
    return [
        score(
            method,
            config,
            60.0,
            f"edge {hz:g} Hz",
            [(tone(hz), np.full(SAMPLES, hz))],
        )
        for method, correction in CORRECTIONS.items()
        for config in ({}, correction)
        for hz in EDGES_HZ
    ]


def dropouts() -> list[Row]:
    """Return the mask around a 0.3 s interruption of a 60 Hz tone."""
    voltage = tone(60.0)
    voltage[slice(*GAP)] = 0.0
    rows = []
    for method, correction in CORRECTIONS.items():
        for config in ({}, correction):
            hz, masks = both(method, 60.0, config, voltage)
            for policy in POLICIES:
                mask = masks[policy]
                lost = np.flatnonzero(~mask[slice(*GAP)])
                back = np.flatnonzero(mask[GAP[1] :])
                after = slice(GAP[1], GAP[1] + 2_000)
                rows.append(
                    {
                        "method": method,
                        "options": describe(config),
                        "policy": policy,
                        "valid_fraction_in_gap": float(np.mean(mask[slice(*GAP)])),
                        "first_invalid_after_loss": int(lost[0]) if lost.size else None,
                        "first_valid_after_return": int(back[0]) if back.size else None,
                        "max_abs_error_200ms_after_return_hz": float(
                            np.max(np.abs(hz[after] - 60.0)[mask[after]]),
                        ),
                    },
                )
    return rows


def pairs() -> list[Row]:
    """Compare two configurations on the support shared by both, per policy."""
    short = {"window_size": 128}
    cases = [
        ("FFTPeak", short, "FFTPeak", {**short, **CORRECTIONS["FFTPeak"]}),
        ("RDFT", {}, "WLS", {}),
    ]
    rows = []
    for nominal in (50.0, 60.0):
        for first, first_config, second, second_config in cases:
            a_hz, a = both(first, nominal, first_config, tone(nominal))
            b_hz, b = both(second, nominal, second_config, tone(nominal))
            for policy in POLICIES:
                shared = (a[policy] & b[policy])[SETTLE:]
                rows.append(
                    {
                        "nominal_hz": nominal,
                        "policy": policy,
                        "first": f"{first} {describe(first_config)}",
                        "second": f"{second} {describe(second_config)}",
                        "coverage_first": float(np.mean(a[policy][SETTLE:])),
                        "coverage_second": float(np.mean(b[policy][SETTLE:])),
                        "coverage_shared": float(np.mean(shared)),
                        "rmse_first_hz": rmse((a_hz[SETTLE:] - nominal)[shared]),
                        "rmse_second_hz": rmse((b_hz[SETTLE:] - nominal)[shared]),
                        "comparison": (
                            "eligible"
                            if np.mean(shared) >= SHARED_SUPPORT
                            else "withheld"
                        ),
                    },
                )
    return rows


TABLES: dict[str, Callable[[], list[Row]]] = {
    "validez-304.csv": fixtures,
    "validez-304-ipdft291.csv": ipdft_fixtures,
    "validez-304-bordes.csv": edges,
    "validez-304-cortes.csv": dropouts,
    "validez-304-pares.csv": pairs,
}


def formatted(row: Row) -> dict[str, str]:
    """Return the CSV text of a row. None becomes an empty field."""
    return {
        k: "" if v is None else f"{v:.6f}" if isinstance(v, float) else str(v)
        for k, v in row.items()
    }


def baseline_class(method: str, revision: str) -> type[BaseEstimator]:
    """Load one estimator class from the source stored at a Git revision."""
    path, name = SOURCES[method]
    source = subprocess.run(
        [
            "git",
            "show",
            f"{revision}:src/openfreqbench/estimators/monophasic/{path}",
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
    ).stdout
    module = ModuleType(f"baseline304_{method}")
    exec(compile(source, path, "exec"), module.__dict__)
    cls = module.__dict__[name]
    if not issubclass(cls, BaseEstimator):
        raise TypeError(f"{name} is not an estimator")
    return cls


def identity(revision: str) -> int:
    """Compare default outputs bit for bit and return the number of traces."""
    rng = np.random.default_rng(304)
    interrupted = tone(60.0)
    interrupted[slice(*GAP)] = 0.0
    corrupted = tone(60.0)
    corrupted[7_000] = np.nan
    signals = [
        tone(60.0),
        tone(50.0),
        tone(41.0),
        tone(100.0),
        tone(60.3) + 0.05 * rng.standard_normal(SAMPLES),
        absent("silence"),
        absent("constant"),
        absent("noise only"),
        interrupted,
        corrupted,
    ]
    windows: dict[str, list[Row]] = {
        "IpDFT": [{}, {"window_size": 256}],
        "FFTPeak": [{}, {"window_size": 64}, {"window_size": 128}],
        "RDFT": [{}, {"window_size": 128, "phase_avg": 32}],
        "WLS": [{}, {"window_size": 128, "hop_size": 256}],
    }
    count = 0
    for method, correction in CORRECTIONS.items():
        old_class = baseline_class(method, revision)
        for option in ({}, correction):
            for window in windows[method]:
                config = settings(method, 60.0, {**window, **option})
                for index, signal in enumerate(signals):
                    voltage = signal[:12_000]  # covers the gap and the recovery
                    old = old_class(config=config)
                    new = EstimatorRegistry.build(method, config=config)
                    results = [
                        (*stream(e, voltage), e.run(voltage)) for e in (old, new)
                    ]
                    for before, after in zip(*results, strict=True):
                        if before.tobytes() != after.tobytes():
                            raise RuntimeError(f"{method} {config} signal {index}")
                    count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path, help="existing folder without tables")
    action.add_argument("--identity", metavar="REV", help="for example, origin/main")
    args = parser.parse_args()
    if args.identity:
        print(f"{identity(args.identity)} traces identical to {args.identity}")
        return
    for name, build in TABLES.items():
        rows = [formatted(row) for row in build()]
        with (args.output / name).open("x", encoding="utf-8", newline="") as stream_:
            writer = csv.DictWriter(stream_, rows[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    main()
