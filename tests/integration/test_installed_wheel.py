"""Build the actual distribution and isolate the import from the checkout."""

from __future__ import annotations

from email.parser import BytesParser
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile

import pytest
from scripts.release_version import read_version

ROOT = Path(__file__).resolve().parents[2]
STARTER = "openfreqbench/recipes/paired_ibr.yaml"


def check_wheel(files: list[str]) -> None:
    if STARTER not in files:
        raise ValueError(f"Missing packaged study: {STARTER}")
    if any(
        not (name.startswith("openfreqbench/") or ".dist-info/" in name)
        for name in files
    ):
        raise ValueError("Unexpected file outside the package")


def test_missing_starter_is_a_distribution_failure():
    with pytest.raises(ValueError, match="Missing packaged study"):
        check_wheel(["openfreqbench/__init__.py"])


def test_installed_wheel_cli(tmp_path):
    env = dict(os.environ)
    for name in ("PYTHONPATH", "PYTHONHOME", "OFB_NATIVE_LIBRARY"):
        env.pop(name, None)
    env["PYTHONUTF8"] = "1"
    env["PIP_NO_INDEX"] = "1"
    project = tmp_path / "project"
    project.mkdir()
    for name in ("pyproject.toml", "LICENSE", "THIRD_PARTY_NOTICES.md", "README.md"):
        shutil.copyfile(ROOT / name, project / name)
    shutil.copytree(
        ROOT / "src/openfreqbench",
        project / "src/openfreqbench",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )

    def invoke(*args):
        return subprocess.check_output(
            [sys.executable, *args],
            env=env,
            cwd=tmp_path,
            text=True,
            encoding="utf-8",
        )

    invoke("-m", "pip", "wheel", "--no-build-isolation", "--no-deps", str(project))
    (wheel,) = tmp_path.glob("*.whl")
    with ZipFile(wheel) as archive:
        files = archive.namelist()
        check_wheel(files)
        meta = BytesParser().parsebytes(
            archive.read(next(f for f in files if f.endswith("/METADATA"))),
        )
        assert (
            meta["Version"] == read_version(ROOT / "src/openfreqbench/_version.py")[0]
        )
        assert meta["License-Expression"] == "Apache-2.0"
        assert any(f.endswith("/licenses/LICENSE") for f in files)
        notice = next(
            f for f in files if f.endswith("/licenses/THIRD_PARTY_NOTICES.md")
        )
        assert b"Copyright (c) 2026 Juan Lugo" in archive.read(notice)
    install = tmp_path / "installed"
    invoke("-m", "pip", "install", "--target", str(install), "--no-deps", str(wheel))
    env["PYTHONPATH"] = str(install)
    app = invoke("-c", "import openfreqbench;print(openfreqbench.__file__)").strip()
    assert Path(app).resolve().is_relative_to(install.resolve())
    print("Imported distribution from", app)
    assert (
        invoke("-m", "openfreqbench", "version").strip()
        == f"openfreqbench {meta['Version']}"
    )
    plan = json.loads(invoke("-m", "openfreqbench", "study", "plan", "--runs", "1"))
    assert plan["engine"] == "python" and plan["rows"] == 6
    invoke("-m", "openfreqbench", "study", "run", "--runs", "1", "-o", "evidence")
    assert "Verified 1" in invoke("-m", "openfreqbench", "study", "verify", "evidence")
    example = ROOT / "examples/reference"
    control = json.loads(
        invoke(
            "-m",
            "openfreqbench",
            "reference",
            str(example / "phase.csv"),
            str(example / "frequency.csv"),
            "--nominal-hz",
            "50",
            "--report-rate-hz",
            "50",
            "--reference-rate-hz",
            "50",
            "--kind",
            "simulated",
            "--phase-source",
            "linear-phase",
            "--reference-source",
            "offset-control",
            "--time-base",
            "shared-trigger",
            "--uncertainty-mhz",
            "0",
        ),
    )
    assert control["pairs"] == control["interpolated_pairs"] == 1
    for method in ("increment", "slope5"):
        assert control["methods"][method]["bias_mhz"] == pytest.approx(-10, abs=1e-9)
    matrix = ("-m", "openfreqbench", "matrix")
    assert json.loads(invoke(*matrix, "plan"))["cells"] == 1120
    invoke(
        *matrix,
        "run",
        "--method",
        "Baseline_Passthrough",
        "--method",
        "PI_GRU",
        "--scenario",
        "G1_E2_Gaussian_Noise",
        "--scenario",
        "G4_E18_Chamorro_Event",
        "-o",
        "coverage",
    )
    assert "Verified 4 cells" in invoke(*matrix, "verify", "coverage")
    manifest = json.loads((tmp_path / "coverage" / "manifest.json").read_bytes())
    assert manifest["counts"] == {"case_error": 2, "scored": 1, "unavailable": 1}
