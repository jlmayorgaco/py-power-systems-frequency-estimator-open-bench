"""Optional local batch solver. Only a fixed platform-generated circuit can run."""

from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from openfreqbench.scenarios.ieee13_emt import FS, STOP, Array, netlist


def solve(executable: Path, substeps: int, output: Path) -> tuple[Array, str]:
    binary = executable.resolve(strict=True)
    if not binary.is_file():
        raise ValueError("Expected a local ngspice executable file")
    deck = netlist(substeps)
    (output / f"line-{substeps}.cir").write_text(deck, encoding="ascii", newline="\n")
    with TemporaryDirectory() as scratch:
        folder = Path(scratch)
        (folder / "input.cir").write_text(deck, encoding="ascii")
        run = subprocess.run(
            [str(binary), "-n", "-b", "-o", "solver.log", "input.cir"],
            cwd=folder,
            timeout=60,
            capture_output=True,
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        log = (folder / "solver.log").read_text(encoding="utf-8", errors="replace")
        version = re.search(r"ngspice-([\d.]+)", log, re.IGNORECASE)
        if (
            run.returncode
            or not version
            or re.search(r"error:|aborted|fatal", log, re.I)
        ):
            raise RuntimeError(f"ngspice failed. {log[-750:]}")
        raw = np.loadtxt(folder / "output.dat")
    if raw.ndim != 2 or raw.shape[1] != 4 or not np.isfinite(raw).all():
        raise ValueError("Invalid transient data")
    if raw[0, 0] > 0:
        raw = np.vstack([np.zeros(4), raw])
    steps = np.diff(raw[:, 0])
    if (
        raw[0, 0] != 0
        or raw[-1, 0] < STOP
        or np.any(steps <= 0)
        or np.max(steps) > 1.0001 / (FS * substeps)
    ):
        raise ValueError("Incomplete, nonmonotonic or undersampled transient")
    grid = np.arange(round(STOP * FS) + 1) / FS
    return (
        np.column_stack([np.interp(grid, raw[:, 0], raw[:, i]) for i in (1, 2, 3)]),
        version[1],
    )
