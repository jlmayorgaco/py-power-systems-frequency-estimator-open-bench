"""Reproduce the two frozen UKF controls for issue 212."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from scripts.frozen_source import export_tree

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/next/evidencia/kalman212/controls.json"
REVISIONS = (
    ("80c0a80eb127961cbd0795d1f894996470e951ad", 0.600855),
    ("2f9736487cec7de15113004efabe31709a927ddf", 1.164019),
)
CONFIG = dict(fs=10000.0, q_omega=1.0, r=0.01, alpha=0.001, beta=2.0, kappa=0.0)
SIGNAL = dict(samples=20000, frequency_hz=59.5, amplitude=1.0, phase_rad=0.0)
TOLERANCE = 1e-6

# Executed in a separate interpreter with only the archived package on PYTHONPATH.
WORKER = r"""
import gzip, hashlib, json, sys
from pathlib import Path
import numpy as np
import openfreqbench
from openfreqbench.estimators.registry import EstimatorRegistry
assert Path(openfreqbench.__file__).resolve().is_relative_to(Path.cwd().resolve())
config, spec = json.loads(sys.argv[1])
method = EstimatorRegistry.build('UKF', config=config)
assert method.default_config() == config
t = np.arange(spec['samples'], dtype=np.float64) / config['fs']
analytic = spec['amplitude'] * np.sin(2 * np.pi * spec['frequency_hz'] * t + spec['phase_rad'])
signal = np.frombuffer(gzip.decompress(Path(sys.argv[2]).read_bytes()), dtype='<f8')
np.testing.assert_allclose(signal,analytic,rtol=0,atol=2e-15)
values = [method.update(float(v), float(s)) for v, s in zip(signal, t, strict=True)]
y = np.array([v.frequency_hz for v in values])
valid = np.array([v.valid for v in values], dtype=bool)
assert np.array_equal(valid, np.arange(spec['samples']) >= 333)
assert np.isfinite(y[valid]).all()
if len(sys.argv)>3:
    with gzip.GzipFile(sys.argv[3], 'wb', mtime=0) as stream:
        stream.write(np.where(valid,y,np.nan).astype('<f8').tobytes())
def digest(data):
    return hashlib.sha256(data).hexdigest()
package = Path(openfreqbench.__file__).resolve().parent
files = {p.relative_to(package).as_posix(): digest(p.read_bytes())
         for p in sorted(package.rglob('*.py'))}
print(json.dumps(dict(rmse_hz=float(np.sqrt(np.mean((y[valid] - spec['frequency_hz'])**2))),
    first_valid=int(np.flatnonzero(valid)[0]), valid_count=int(valid.sum()),
    mask_sha256=digest(valid.tobytes()), signal_sha256=digest(signal.astype('<f8').tobytes()),
    source_sha256=digest(Path(sys.modules[type(method).__module__].__file__).read_bytes()),
    package_python_sha256=files, python=sys.version.split()[0], numpy=np.__version__)))
"""


def validate(rows: list[dict], *, portability: bool = False) -> None:
    if len(rows) != len(REVISIONS):
        raise ValueError("Expected both frozen controls")
    for row, (revision, expected) in zip(rows, REVISIONS, strict=True):
        if (
            row["revision"] != revision
            or not math.isfinite(row["rmse_hz"])
            or (not portability and abs(row["rmse_hz"] - expected) > TOLERANCE)
            or row["first_valid"] != 333
            or row["valid_count"] != 19667
        ):
            raise ValueError(
                f"Archived control {revision}, RMSE={row['rmse_hz']!r}, expected {expected} +/- {TOLERANCE}, first={row['first_valid']}, valid={row['valid_count']}",
            )
    for key in ("mask_sha256", "signal_sha256"):
        if rows[0][key] != rows[1][key]:
            raise ValueError(f"Controls have different {key}")


def config_hash(config: dict) -> str:
    raw = json.dumps(
        config,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()
    return hashlib.sha256(raw).hexdigest()


def verify_stored(stored: dict, replay: dict, *, portability: bool = False) -> None:
    """Allow platform floating-point variation while checking both source trees."""
    validate(stored["controls"])
    validate(replay["controls"], portability=portability)
    for document in (stored, replay):
        if document["config_sha256"] != config_hash(document["config"]):
            raise ValueError("Incorrect control configuration digest")
        if (
            document["config"] != CONFIG
            or document["signal"] != SIGNAL
            or document["tolerance_hz"] != TOLERANCE
        ):
            raise ValueError("Changed UKF control definition")
    for a, b in zip(stored["controls"], replay["controls"], strict=True):
        for key in (
            "revision",
            "source_sha256",
            "package_python_sha256",
            "mask_sha256",
            "signal_sha256",
            "expected_rmse_hz",
        ):
            if a[key] != b[key]:
                raise ValueError(f"Changed archived control {key}")
        if not portability and abs(a["rmse_hz"] - b["rmse_hz"]) > TOLERANCE:
            raise ValueError("RMSE drift exceeds the registered tolerance")


def reproduce(*, write_traces: Path | None = None, portability: bool = False) -> dict:
    rows = []
    for revision, expected in REVISIONS:
        with tempfile.TemporaryDirectory(prefix="ofb-ukf212-") as tmp:
            tree = Path(tmp) / "study"
            export_tree(ROOT, tree, revision, ("src/openfreqbench",))
            env = dict(
                os.environ,
                PYTHONPATH=str(tree / "src"),
                PYTHONNOUSERSITE="1",
                OPENBLAS_NUM_THREADS="1",
                MKL_NUM_THREADS="1",
                OMP_NUM_THREADS="1",
            )
            raw = subprocess.check_output(
                [
                    sys.executable,
                    "-B",
                    "-c",
                    WORKER,
                    json.dumps([CONFIG, SIGNAL]),
                    str(EVIDENCE.with_name("sine595.f64le.gz")),
                    *(
                        [str((write_traces / f"ukf-{revision[:7]}.f64le.gz").resolve())]
                        if write_traces is not None
                        else []
                    ),
                ],
                cwd=tree,
                env=env,
            )
            row = json.loads(raw)
            row.update(revision=revision, expected_rmse_hz=expected)
            rows.append(row)
    validate(rows, portability=portability)
    return dict(
        config=CONFIG,
        config_sha256=config_hash(CONFIG),
        signal=SIGNAL,
        tolerance_hz=TOLERANCE,
        controls=rows,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument(
        "--portability",
        action="store_true",
        help="Describe cross-platform numerical drift. This is not the acceptance gate.",
    )
    parser.add_argument(
        "--traces",
        type=Path,
        help="Optional new output folder for full masked predictions",
    )
    args = parser.parse_args()
    if args.traces:
        args.traces.mkdir(parents=True, exist_ok=False)
    result = reproduce(write_traces=args.traces, portability=args.portability)
    if args.write:
        EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
        EVIDENCE.write_text(
            json.dumps(result, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    else:
        stored = json.loads(EVIDENCE.read_text(encoding="utf-8"))
        verify_stored(stored, result, portability=args.portability)
        if args.portability:
            for old, new in zip(stored["controls"], result["controls"], strict=True):
                delta = new["rmse_hz"] - old["rmse_hz"]
                matched = (
                    abs(delta) <= TOLERANCE
                    and abs(new["rmse_hz"] - new["expected_rmse_hz"]) <= TOLERANCE
                )
                print(
                    f"Portability only: {new['revision']} drift {delta:.12g} Hz, meets reference tolerance={matched}",
                )
    for row in result["controls"]:
        print(row["revision"], row["rmse_hz"], row["first_valid"], row["valid_count"])


if __name__ == "__main__":
    main()
