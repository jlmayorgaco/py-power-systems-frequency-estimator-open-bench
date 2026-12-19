"""Run the pinned #238 study independently of the installed estimator defaults."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from scripts.frozen_source import export_tree

ROOT = Path(__file__).resolve().parents[1]
REVISION = "90a25922c2a7f8473055fcd285785f0e8573708f"
INPUTS = (
    "src/openfreqbench",
    "scripts/catalog238.py",
    "docs/next/protocols/catalog238.json",
    "legacy_sgsma/chamorro_case7_3ph.csv",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("Expected at least one worker")
    with tempfile.TemporaryDirectory(prefix="ofb-238-") as folder:
        tree = Path(folder) / "study"
        export_tree(ROOT, tree, REVISION, INPUTS)
        env = dict(os.environ, PYTHONPATH=str(tree / "src"), PYTHONNOUSERSITE="1")
        for key in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
            env[key] = "1"
        subprocess.run(
            [
                sys.executable,
                "-B",
                "scripts/catalog238.py",
                "run",
                "--output",
                str(args.output.resolve()),
                "--workers",
                str(args.workers),
            ],
            cwd=tree,
            env=env,
            check=True,
        )


if __name__ == "__main__":
    main()
