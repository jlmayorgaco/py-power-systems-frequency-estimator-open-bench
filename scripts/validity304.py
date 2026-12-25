"""Report coverage next to error for the two validity policies of #304.

Both policies run on the same samples. They must deliver the same frequencies
and the "in-band-v1" mask must be contained in the "legacy-v1" mask, otherwise
the script stops. Coverage divides by every planned sample. Following #209, a
row whose shared valid support covers less than 95 % is marked "withheld".

``--identity REV`` instead checks that the default outputs of the working tree
equal, bit for bit, those of the four source files at a Git revision.
``--check`` recalculates every table and compares it with the committed one.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
import csv
from functools import partial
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
ABSENT = (
    "silence",
    "constant",
    "noise only",
    "constant with 1 ULP steps",
    "constant with 1e-4 steps",
    "decaying constant",
    "ramp",
    "1e-300 alternation",
)
OUTSIDE_HZ = (20.0, 30.0, 39.0, 85.0, 100.0, 120.0, 300.0)
EDGES_HZ = (40.5, 41.0, 42.0, 44.0, 46.0, 48.0, 72.0, 74.0, 76.0, 78.0, 79.0, 79.5)
GAP = (8_000, 11_000)
GAP_SHIFTS = tuple(range(0, 16 * 97, 97))
NEAR_HZ = (20.0, 30.0, 38.0, 39.0, 39.5, 80.5, 81.0, 82.0, 85.0, 100.0)
NEAR_WINDOWS = {"IpDFT": (128, 256, 512, 1024), "FFTPeak": (128, 256, 512)}
NEAR_SAMPLES = 6_000
PHASES_RAD = (0.0, np.pi / 4, np.pi / 2, 3 * np.pi / 4)
TOLERANCE = 1e-3

Trace = tuple[np.ndarray[Any, Any], np.ndarray[Any, Any]]
Row = dict[str, Any]
Job = Callable[[], Row]


def tone(frequency_hz: float) -> np.ndarray[Any, Any]:
    """Return the unit sine used in #294."""
    return np.sin(2 * np.pi * frequency_hz * np.arange(1, SAMPLES + 1) / FS)


def absent(kind: str) -> np.ndarray[Any, Any]:
    """Return an input without any tone."""
    if kind == "silence":
        return np.zeros(SAMPLES)
    ones = np.ones(SAMPLES)
    n = np.arange(SAMPLES)
    if kind == "constant":
        return ones
    if kind == "constant with 1 ULP steps":
        return np.where(n % 97 == 0, np.nextafter(1.0, 2.0), ones)
    if kind == "constant with 1e-4 steps":
        return np.where(n % 97 == 0, 1.0 + 1e-4, ones)
    if kind == "decaying constant":
        return np.exp(-n / 300.0)
    if kind == "ramp":
        return n / FS
    if kind == "1e-300 alternation":
        return np.where(n % 2, 1e-300, 0.0)
    if kind != "noise only":
        raise ValueError(f"Unknown input: {kind}")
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


def tone_row(
    method: str,
    config: Row,
    nominal_hz: float,
    hz: float,
    fixture: str,
    start: int = SETTLE,
    stop: int = SAMPLES,
) -> Row:
    part = (tone(hz), np.full(SAMPLES, hz))
    return score(method, config, nominal_hz, fixture, [part], start, stop)


def absent_row(method: str, config: Row, kind: str) -> Row:
    part = (absent(kind), np.full(SAMPLES, np.nan))
    return score(method, config, 60.0, kind, [part])


def fixtures() -> list[Job]:
    """Return the #294 tones and short windows plus inputs without an in-band tone."""
    jobs: list[Job] = []

    def add(method: str, config: Row, nominal: float, hz: float, label: str) -> None:
        jobs.append(partial(tone_row, method, config, nominal, hz, label))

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
            jobs += [partial(absent_row, method, config, kind) for kind in ABSENT]
    startup = {"window_size": 128, "hop_size": 256}
    label = "first 1000 samples"
    jobs.append(partial(tone_row, "WLS", startup, 50.0, 50.0, label, 0, 1000))
    return jobs


def ipdft_fixtures() -> list[Job]:
    """Repeat the #291 records, drawn in the same order from the same seed.

    As in #291, the planned samples include the 1023 of the first window.
    """
    time = np.arange(ipdft291.SAMPLES) / FS
    rng = np.random.default_rng(ipdft291.SEED)
    jobs: list[Job] = []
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
            jobs.append(
                partial(score, "IpDFT", config, nominal, label, parts, 0, time.size),
            )
    return jobs


def edges() -> list[Job]:
    """Return tones that lie in the band but close to its limits."""
    return [
        partial(tone_row, method, config, 60.0, hz, f"edge {hz:g} Hz")
        for method, correction in CORRECTIONS.items()
        for config in ({}, correction)
        for hz in EDGES_HZ
    ]


def outside_row(method: str, config: Row, hz: float) -> Row:
    """Pool four phases of a tone outside the band after the first window."""
    masks, errors = [], []
    n = np.arange(NEAR_SAMPLES)
    for phase in PHASES_RAD:
        voltage = np.sin(2 * np.pi * hz * n / FS + phase)
        policy = {**settings(method, 60.0, config), "validity_policy": "in-band-v1"}
        delivered, mask = stream(
            EstimatorRegistry.build(method, config=policy),
            voltage,
        )
        first = int(config["window_size"]) - 1
        masks.append(mask[first:])
        errors.append(np.abs(delivered - hz)[first:])
    mask, error = np.concatenate(masks), np.concatenate(errors)
    return {
        "method": method,
        "options": describe(config),
        "tone_hz": hz,
        "phases": len(PHASES_RAD),
        "coverage_in_band": float(np.mean(mask)),
        "max_abs_error_in_band_hz": float(np.max(error[mask])) if mask.any() else None,
    }


def outside() -> list[Job]:
    """Return tones near the band and short windows for the spectral methods."""
    return [
        partial(outside_row, method, {"window_size": window, **option}, hz)
        for method, windows in NEAR_WINDOWS.items()
        for option in ({}, CORRECTIONS[method])
        for window in windows
        for hz in NEAR_HZ
    ]


def dropout_row(method: str, config: Row, policy: str) -> Row:
    """Return ranges over the position of a 0.3 s gap in a 60 Hz tone."""
    inside, lost, back, worst = [], [], [], []
    base = {**settings(method, 60.0, config), "validity_policy": policy}
    for shift in GAP_SHIFTS:
        start, stop = GAP[0] + shift, GAP[1] + shift
        voltage = tone(60.0)[: stop + 2_000]
        voltage[start:stop] = 0.0
        hz, mask = stream(EstimatorRegistry.build(method, config=base), voltage)
        inside.append(float(np.mean(mask[start:stop])))
        if not mask[start:stop].all():
            lost.append(int(np.argmin(mask[start:stop])))
        back.append(int(np.argmax(mask[stop:])))
        worst.append(float(np.max(np.abs(hz[stop:] - 60.0)[mask[stop:]])))
    return {
        "method": method,
        "options": describe(config),
        "policy": policy,
        "gap_positions": len(GAP_SHIFTS),
        "max_valid_fraction_in_gap": max(inside),
        "min_first_invalid_after_loss": min(lost, default=None),
        "max_first_invalid_after_loss": max(lost, default=None),
        "min_first_valid_after_return": min(back),
        "max_first_valid_after_return": max(back),
        "min_worst_error_200ms_after_return_hz": min(worst),
        "max_worst_error_200ms_after_return_hz": max(worst),
    }


def dropouts() -> list[Job]:
    return [
        partial(dropout_row, method, config, policy)
        for method, correction in CORRECTIONS.items()
        for config in ({}, correction)
        for policy in POLICIES
    ]


def pair_row(
    nominal_hz: float,
    policy: str,
    first: tuple[str, Row],
    second: tuple[str, Row],
) -> Row:
    """Compare two configurations on the support shared by both."""
    a_hz, a_masks = both(first[0], nominal_hz, first[1], tone(nominal_hz))
    b_hz, b_masks = both(second[0], nominal_hz, second[1], tone(nominal_hz))
    a, b = a_masks[policy][SETTLE:], b_masks[policy][SETTLE:]
    shared = a & b
    return {
        "nominal_hz": nominal_hz,
        "policy": policy,
        "first": f"{first[0]} {describe(first[1])}",
        "second": f"{second[0]} {describe(second[1])}",
        "coverage_first": float(np.mean(a)),
        "coverage_second": float(np.mean(b)),
        "coverage_shared": float(np.mean(shared)),
        "rmse_first_hz": rmse((a_hz[SETTLE:] - nominal_hz)[shared]),
        "rmse_second_hz": rmse((b_hz[SETTLE:] - nominal_hz)[shared]),
        "comparison": "eligible" if np.mean(shared) >= SHARED_SUPPORT else "withheld",
    }


def pairs() -> list[Job]:
    short = {"window_size": 128}
    cases = [
        (("FFTPeak", short), ("FFTPeak", {**short, **CORRECTIONS["FFTPeak"]})),
        (("RDFT", {}), ("WLS", {})),
    ]
    return [
        partial(pair_row, nominal, policy, first, second)
        for nominal in (50.0, 60.0)
        for first, second in cases
        for policy in POLICIES
    ]


TABLES: dict[str, Callable[[], list[Job]]] = {
    "validez-304.csv": fixtures,
    "validez-304-ipdft291.csv": ipdft_fixtures,
    "validez-304-bordes.csv": edges,
    "validez-304-exterior.csv": outside,
    "validez-304-cortes.csv": dropouts,
    "validez-304-pares.csv": pairs,
}


def formatted(row: Row) -> dict[str, str]:
    """Return the CSV text of a row. None becomes an empty field."""
    return {
        k: "" if v is None else f"{v:.6f}" if isinstance(v, float) else str(v)
        for k, v in row.items()
    }


def differences(name: str, folder: Path, every: int = 1) -> list[str]:
    """Recalculate one row in ``every`` and describe those that disagree."""
    with (folder / name).open(encoding="utf-8", newline="") as stream_:
        stored = list(csv.DictReader(stream_))
    jobs = TABLES[name]()
    if len(jobs) != len(stored):
        return [f"{name}: {len(stored)} rows stored, {len(jobs)} expected"]
    found = []
    for job, old in list(zip(jobs, stored, strict=True))[::every]:
        new = formatted(job())
        same = new.keys() == old.keys()
        for key in new if same else ():
            try:
                same &= abs(float(new[key]) - float(old[key])) <= TOLERANCE
            except ValueError:
                same &= new[key] == old[key]
        if not same:
            found.append(f"{name}: stored {old}, calculated {new}")
    return found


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


def identity(revision: str, every: int = 1) -> int:
    """Compare one trace in ``every`` bit for bit and return how many ran."""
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
    seen = count = 0
    for method, correction in CORRECTIONS.items():
        old_class = baseline_class(method, revision)
        for option in ({}, correction):
            for window in windows[method]:
                config = settings(method, 60.0, {**window, **option})
                for index, signal in enumerate(signals):
                    seen += 1
                    if (seen - 1) % every:
                        continue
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
    action.add_argument("--check", type=Path, help="folder with the stored tables")
    args = parser.parse_args()
    if args.identity:
        print(f"{identity(args.identity)} traces identical to {args.identity}")
        return
    if args.check:
        found = [text for name in TABLES for text in differences(name, args.check)]
        if found:
            raise SystemExit("\n".join(found))
        print(f"{len(TABLES)} tables reproduced")
        return
    for name, build in TABLES.items():
        rows = [formatted(job()) for job in build()]
        with (args.output / name).open("x", encoding="utf-8", newline="") as stream_:
            writer = csv.DictWriter(stream_, rows[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    main()
