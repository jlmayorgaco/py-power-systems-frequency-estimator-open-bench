from __future__ import annotations

import json
import math
from pathlib import Path
import random
import shutil
import subprocess

import pytest

from openfreqbench.application.field import phase_estimates

ROOT = Path(__file__).resolve().parents[2]
TOLERANCE_HZ = 1e-9


def test_wasm_matches_python_phase_estimates_and_handles_failures() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is needed for the WebAssembly parity check")
    rng = random.Random(191)
    vectors = [
        [0, 0, 0, 0, 0, 0],
        [179, -179, -177, -175, -173, -171],
        [-180, 180, -179, 179, 178, 177],
        [0, 180, 0, 0, 0, 0],
        [0, 0, 0, 0, 0],
        [181, 0, 0, 0, 0, 0],
        [None, 0, 0, 0, 0, 0],
    ]
    for _ in range(50):
        angle = rng.uniform(-180, 180)
        vector = [angle]
        for _ in range(5):
            angle = (angle + rng.uniform(-90, 90) + 180) % 360 - 180
            vector.append(angle)
        vectors.append(vector)
    parameters = [
        [f, r, perturb]
        for f in (45, 49.9, 50, 50.5, 55)
        for r in (-2, 0, 2)
        for perturb in (False, True)
    ]
    completed = subprocess.run(
        [node, str(ROOT / "scripts/wasm_parity.cjs")],
        input=json.dumps({"vectors": vectors, "parameters": parameters}),
        text=True,
        capture_output=True,
        check=True,
    )
    output = json.loads(completed.stdout)
    for i, result in enumerate(output["vectors"]):
        if i in (3, 4, 5, 6):
            assert result["estimates"] is None
            continue
        expected = phase_estimates(result["angles"])
        assert result["estimates"] == pytest.approx(expected, abs=TOLERANCE_HZ, rel=0)
    for (frequency, _, perturb), result in zip(
        parameters,
        output["signals"],
        strict=True,
    ):
        expected = phase_estimates(result["angles"])
        assert result["estimates"] == pytest.approx(expected, abs=TOLERANCE_HZ, rel=0)
        if not perturb:
            assert all(
                math.isclose(v, frequency, abs_tol=TOLERANCE_HZ) for v in expected
            )
