"""Reproduce the two frozen UKF controls for issue 212."""

from __future__ import annotations

import argparse
import json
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
import hashlib, json, sys
from pathlib import Path
import numpy as np
import openfreqbench
from openfreqbench.estimators.registry import EstimatorRegistry
assert Path(openfreqbench.__file__).resolve().is_relative_to(Path.cwd().resolve())
config, spec = json.loads(sys.argv[1])
method = EstimatorRegistry.build('UKF', config=config)
assert method.default_config() == config
t = np.arange(spec['samples'], dtype=np.float64) / config['fs']
signal = spec['amplitude'] * np.sin(2 * np.pi * spec['frequency_hz'] * t + spec['phase_rad'])
values = [method.update(float(v), float(s)) for v, s in zip(signal, t, strict=True)]
y = np.array([v.frequency_hz for v in values])
valid = np.array([v.valid for v in values], dtype=bool)
assert np.array_equal(valid, np.arange(spec['samples']) >= 333)
assert np.isfinite(y[valid]).all()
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


def validate(rows: list[dict]) -> None:
    if len(rows) != len(REVISIONS):
        raise ValueError("Expected both frozen controls")
    for row, (revision, expected) in zip(rows, REVISIONS, strict=True):
        if (
            row["revision"] != revision
            or not abs(row["rmse_hz"] - expected) <= TOLERANCE
            or row["first_valid"] != 333
            or row["valid_count"] != 19667
        ):
            raise ValueError("Control differs from the acceptance criteria")
    for key in ("mask_sha256", "signal_sha256"):
        if rows[0][key] != rows[1][key]:
            raise ValueError(f"Controls have different {key}")


def reproduce() -> dict:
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
                [sys.executable, "-B", "-c", WORKER, json.dumps([CONFIG, SIGNAL])],
                cwd=tree,
                env=env,
            )
            row = json.loads(raw)
            row.update(revision=revision, expected_rmse_hz=expected)
            rows.append(row)
    validate(rows)
    return dict(config=CONFIG, signal=SIGNAL, tolerance_hz=TOLERANCE, controls=rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = reproduce()
    if args.write:
        EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
        EVIDENCE.write_text(
            json.dumps(result, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    else:
        stored = json.loads(EVIDENCE.read_text(encoding="utf-8"))
        # Runtime versions are recorded for provenance and may differ on replay.
        for document in (stored, result):
            for row in document["controls"]:
                row.pop("python")
                row.pop("numpy")
        if stored != result:
            raise SystemExit("Evidence differs from the reproduced controls")
    for row in result["controls"]:
        print(row["revision"], row["rmse_hz"], row["first_valid"], row["valid_count"])


if __name__ == "__main__":
    main()
