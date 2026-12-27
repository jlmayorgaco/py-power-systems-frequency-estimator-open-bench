"""Inventory of the nominal frequency in every registered estimator (#340).

``--build`` writes the inventory, ``--check`` rebuilds it and compares it, and
``--identity`` compares outputs with BASELINE when ``nominal_hz`` is left out.
The code sites and the probes are measured. ``role`` and ``stays_fixed`` were
written by hand after reading the source.
"""

from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import inspect
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import textwrap
from typing import Any
import warnings

import numpy as np

from openfreqbench.estimators.common.base import BaseEstimator
from openfreqbench.estimators.registry import EstimatorRegistry

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs/next/evidencia/nominal340/inventory.csv"
BASELINE = "0552b7bc17b1484b141764065cb0cb2ae83d924e"
FS = 10_000
KALMAN = "Kalman family, out of scope here (#341)"
BAND = "band 40-80 Hz"
SAMPLES = f"{BAND}; windows in samples"
PLL = f"{BAND} as clamp; loop gains"
ANSWER = "only the value delivered without an estimate"
VALID = "can be marked valid"  # measured in nominal340-posterior/filler.csv
Row = dict[str, Any]

# method: (what the nominal does, what stays fixed when nominal_hz is given)
NOTES: dict[str, tuple[str, str]] = {
    "Baseline_Passthrough": ("the output itself", "nothing"),
    "SOGI_PLL": (
        "start, feed-forward, startup mask, clamp at +-10 Hz",
        "loop gains; accepts nominal_hz outside 40-80 Hz",
    ),
    "SRF_PLL": (
        "start, feed-forward, startup mask",
        f"{PLL}; integrator limited to nominal +-20 Hz",
    ),
    "DDSRF_PLL": (
        "start, feed-forward, startup mask, one-cycle window",
        f"{PLL}; integrator limited to nominal +-20 Hz",
    ),
    "SOGI_FLL": ("start, startup mask, one-cycle and half-cycle windows", PLL),
    "DSOGI_FLL": ("start, startup mask", PLL),
    "EPLL": ("start, startup mask", PLL),
    "ANF": ("start, startup mask, amplitude time constant", PLL),
    "TFT": ("model frequency, value without an estimate", SAMPLES),
    "DynamicPhasor": ("model frequency, value without an estimate", SAMPLES),
    "Goertzel": (f"centre bin, value without an estimate, which {VALID}", SAMPLES),
    "RDFT": (
        "bin, and window under nominal-cycles-v1",
        f"{SAMPLES}; 60 Hz before the first estimate, marked invalid; "
        "accepts nominal_hz outside the band",
    ),
    "Hilbert_IF": (
        "filter centre, value without an estimate",
        f"{SAMPLES}; filter half-width 40 Hz",
    ),
    "TKEO_DESA2": (
        f"start of the held value, which {VALID}, and of the 5 Hz jump gate",
        f"{BAND}; smooth_win of 167 samples, one cycle of 60 Hz",
    ),
    "ZeroCrossing": ("start, startup mask", SAMPLES),
    "IZC": ("start, startup mask", SAMPLES),
    "RLS": ("starting coefficients, value without an estimate", SAMPLES),
    "RLS_VFF": ("starting coefficients, value without an estimate", SAMPLES),
    "FFTPeak": (f"{ANSWER}, which {VALID}", SAMPLES),
    "IpDFT": (f"{ANSWER}, which {VALID}", SAMPLES),
    "WLS": (ANSWER, SAMPLES),
    "Prony": (ANSWER, SAMPLES),
    "MUSIC": (ANSWER, f"{SAMPLES}; search grid 40-80 Hz"),
    "ESPRIT": (ANSWER, SAMPLES),
    "Koopman_RKDPMU": (ANSWER, f"{SAMPLES}; delay round(fs/240), origin unknown"),
    "PI_GRU": (ANSWER, "+60 Hz output offset of the checkpoint"),
    "LKF": (KALMAN, KALMAN),
    **dict.fromkeys(
        ("EKF_Freq", "RAEKF", "UKF", "CKF", "Adaptive_EKF"),
        (
            "start unless initial_hz is given, startup mask; window under "
            "rms-start-v1; frequency floor under nominal-scaled-v1",
            f"{BAND}; noise parameters; 20 Hz frequency floor by default",
        ),
    ),
    **dict.fromkeys(
        (
            "GRU_Regressor",
            "LSTM_Regressor",
            "BiLSTM_Regressor",
            "TemporalCNN",
            "TCN_Freq",
            "Transformer_Freq",
            "EchoState_Reservoir",
            "MLP_Window",
        ),
        (ANSWER, f"{SAMPLES}; training range 40-80 Hz"),
    ),
}


def sites(cls: type[BaseEstimator]) -> dict[str, str]:
    """Functions of the class and its parents that hold each kind of constant."""
    found: dict[str, list[str]] = {"nominal": [], "literal_60": [], "band": []}
    for owner in cls.__mro__:
        if owner is BaseEstimator or not issubclass(owner, BaseEstimator):
            continue
        tree = ast.parse(textwrap.dedent(inspect.getsource(owner)))
        for function in ast.walk(tree):
            if not isinstance(function, ast.FunctionDef):
                continue
            for node in ast.walk(function):
                name = f"{owner.__name__}.{function.name}"
                if isinstance(node, ast.Attribute):
                    if node.attr == "NOMINAL_FREQ_HZ":
                        found["nominal"].append(name)
                    elif node.attr in ("MIN_VALID_FREQ_HZ", "MAX_VALID_FREQ_HZ"):
                        found["band"].append(name)
                elif isinstance(node, ast.Constant) and node.value == 60:
                    found["literal_60"].append(name)
    return {k: " ".join(sorted(set(v))) for k, v in found.items()}


def trace(name: str, record: np.ndarray, config: Row) -> tuple[np.ndarray, str]:
    """All output fields of ``update()``, and the exception that ended it if any."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # PI_GRU without PyTorch or weights
        estimator = EstimatorRegistry.build(name, config={"fs": float(FS), **config})
    rows = []
    for i, sample in enumerate(record.tolist()):
        try:
            out = estimator.update(sample, i / FS)
        except (ValueError, FloatingPointError, np.linalg.LinAlgError) as error:
            return np.array(rows, dtype=float), type(error).__name__
        rows.append(
            (
                out.frequency_hz,
                out.valid,
                out.phase_rad,
                out.amplitude_pu,
                out.rocof_hz_s,
            ),
        )
    return np.array(rows, dtype=float), ""


def tone(hz: float = 52.0, peak: float = 1.0, samples: int = 1300) -> np.ndarray:
    return peak * np.sin(2 * np.pi * hz * np.arange(samples) / FS + 0.7)


def probe(name: str) -> Row:
    """Effect of asking for 50 Hz, with every key the estimator is known to read."""
    result: Row = {}
    cls = EstimatorRegistry.get(name)
    for key in ("nominal_hz", "f_nom"):
        try:
            given, _ = trace(name, tone(), {key: 50.0})
        except ValueError:
            result[key] = "rejected"
            continue
        plain, _ = trace(name, tone(), {})
        effects = []
        if given[0, 0] != plain[0, 0]:
            effects.append("first value")
        if not np.array_equal(given[:, 1], plain[:, 1]):
            effects.append("mask")
        both = (given[:, 1] == 1) & (plain[:, 1] == 1)
        if not np.array_equal(given[both, 0], plain[both, 0]):
            effects.append("valid values")
        result[key] = " + ".join(effects) or "ignored"
    result["in_defaults"] = " ".join(
        key for key in ("nominal_hz", "f_nom") if key in cls.default_config()
    )
    return result


def outside_band(name: str) -> str:
    """What a nominal of 30 or 90 Hz does: raises, accepted or ignored."""
    if probe(name)["nominal_hz"] == "ignored":
        return "ignored"
    accepted = []
    for nominal in (30.0, 90.0):
        try:
            trace(name, tone(samples=1), {"nominal_hz": nominal})
        except ValueError:
            continue
        accepted.append(f"{nominal:.0f} Hz")
    return f"accepted: {' '.join(accepted)}" if accepted else "raises"


def current(name: str) -> Row:
    """Columns that describe the working tree and need no stored revision."""
    role, fixed = NOTES[name]
    effect = probe(name)["nominal_hz"]
    if (role == KALMAN) != (effect == "ignored"):
        raise RuntimeError(f"Update NOTES for {name}: nominal_hz is now {effect}")
    return {
        "nominal_hz_after": effect,
        "outside_band_after": outside_band(name),
        "role": role,
        "stays_fixed": fixed,
    }


def records() -> list[np.ndarray]:
    rng = np.random.default_rng([340100, 1])
    t = np.arange(2500) / FS
    ramp = np.sin(2 * np.pi * (59 * t + 4 * t * t) + 0.3) + rng.normal(0, 0.007, t.size)
    lost = tone(61.0, 0.8)
    lost[1100:1120] = np.nan
    return [ramp, tone(50.0), tone(47.0, 0.2), np.zeros(1100), lost, tone(95.0)]


VARIANTS: tuple[tuple[str, Row], ...] = (
    ("IpDFT", {"interpolation_policy": "hann-v1", "validity_policy": "in-band-v1"}),
    ("FFTPeak", {"interpolation_policy": "hann-three-point-v1"}),
    ("FFTPeak", {"validity_policy": "in-band-v1"}),
    ("WLS", {"criterion_policy": "real-ls-v1", "validity_policy": "in-band-v1"}),
    ("RDFT", {"window_policy": "nominal-cycles-v1", "validity_policy": "in-band-v1"}),
    ("RDFT", {"window_policy": "nominal-cycles-v1", "nominal_hz": 50.0}),
    ("SOGI_FLL", {"adaptation_policy": "normalized-v1"}),
    ("DSOGI_FLL", {"adaptation_policy": "normalized-v1"}),
    ("ZeroCrossing", {"validity_policy": "measured-v1"}),
    ("ZeroCrossing", {"validity_policy": "fresh-v1"}),
    ("RLS", {"startup_policy": "measured-v1", "covariance_policy": "joseph-v1"}),
    ("Hilbert_IF", {"robust_policy": "median5"}),
    ("Baseline_Passthrough", {"f_nom": 50.0}),
    ("SOGI_PLL", {"nominal_hz": 50.0}),
    ("TFT", {"nominal_hz": 50.0}),
    ("DynamicPhasor", {"nominal_hz": 50.0}),
)


def fingerprint(name: str, config: Row) -> str:
    """Hash of ``update()`` and ``run()`` on tones, a ramp, zeros and NaN."""
    result = hashlib.sha256()
    for record in records():
        values, failure = trace(name, record, config)
        result.update(values.tobytes() + failure.encode())
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        estimator = EstimatorRegistry.build(name, config={"fs": float(FS), **config})
        result.update(np.asarray(estimator.run(records()[1]), dtype=float).tobytes())
    result.update(str(estimator.structural_latency_samples()).encode())
    result.update(json.dumps(estimator.descriptor(), default=str).encode())
    result.update(json.dumps(estimator.default_config(), default=str).encode())
    return result.hexdigest()


def fingerprints() -> dict[str, str]:
    cases = [(name, {}) for name in EstimatorRegistry.list_names()] + list(VARIANTS)
    return {f"{n} {json.dumps(c)}": fingerprint(n, c) for n, c in cases}


def measured() -> Row:
    return {
        name: {**sites(EstimatorRegistry.get(name)), **probe(name)}
        for name in EstimatorRegistry.list_names()
    }


def at_baseline(work: str, revision: str = BASELINE) -> Row:
    """Run ``work`` with the package stored at ``revision``."""
    archive = subprocess.run(
        ["git", "archive", "--format=tar", revision, "src"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    ).stdout
    with tempfile.TemporaryDirectory() as folder:
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(folder, filter="data")
        done = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--work", work],
            cwd=ROOT,
            env={**os.environ, "PYTHONPATH": str(Path(folder) / "src")},
            check=True,
            capture_output=True,
            text=True,
        )
    result: Row = json.loads(done.stdout)
    if Path(result.pop("package")).resolve().is_relative_to(ROOT):
        raise RuntimeError("The comparison did not use the stored revision")
    return result


def differences(revision: str = BASELINE) -> list[str]:
    """Configurations whose fingerprint differs from ``revision``."""
    old, new = at_baseline("fingerprints", revision), fingerprints()
    return [key for key in sorted(old.keys() | new.keys()) if old.get(key) != new[key]]


def build() -> str:
    """The inventory as CSV text."""
    before, names = at_baseline("measured"), EstimatorRegistry.list_names()
    if NOTES.keys() != set(names) or before.keys() != set(names):
        raise RuntimeError("The inventory does not cover the registry")
    target = io.StringIO()
    rows = []
    for name in names:
        old = before[name]
        rows.append(
            {
                "method": name,
                "family_path": EstimatorRegistry.get(name).SPEC.family_path,
                "in_defaults": old["in_defaults"],
                "nominal_hz_before": old["nominal_hz"],
                "f_nom_before": old["f_nom"],
                **current(name),
                "code_nominal_before": old["nominal"],
                "code_literal_60_before": old["literal_60"],
                "code_band_before": old["band"],
            },
        )
    writer = csv.DictWriter(target, list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return target.getvalue()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--build", action="store_true")
    action.add_argument("--check", action="store_true")
    action.add_argument("--identity", action="store_true")
    action.add_argument("--work", choices=("measured", "fingerprints"))
    args = parser.parse_args()
    if args.work:
        import openfreqbench

        work = measured() if args.work == "measured" else fingerprints()
        print(json.dumps({"package": openfreqbench.__file__, **work}))
    elif args.identity:
        changed = differences()
        if changed:
            raise SystemExit(f"Different from {BASELINE}: {changed}")
        print(f"{len(fingerprints())} configurations identical to {BASELINE}")
    elif args.build:
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_text(build(), encoding="utf8", newline="\n")
    elif OUTPUT.read_text(encoding="utf8") != build():
        raise SystemExit("Stale inventory: run python -m scripts.inventory340 --build")
    else:
        print("Current inventory")


if __name__ == "__main__":
    main()
