"""Metadata-only diagnostics for the local OpenFreqBench environment."""

from __future__ import annotations

from importlib import metadata
import json
import os
from pathlib import Path
import shutil
import sys
from typing import Any

from rich.console import Console
import typer

from openfreqbench.application.lab_environment import version_lock

console = Console(highlight=False)
_THREAD_VARS = (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "TBB_NUM_THREADS",
)
_OPTIONAL = ("numba", "dss-python", "openpyxl", "pyarrow")


def _optional_versions() -> dict[str, str | None]:
    result: dict[str, str | None] = {}
    for name in _OPTIONAL:
        try:
            result[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            result[name] = None
    return dict(sorted(result.items()))


def _dataset_summary(path: Path) -> dict[str, Any]:
    """Inspect only known paired-panel files and report inventory presence."""
    plan_path = path / "plan.json"
    runtime_path = path / "runtime.json"
    traces = path / "traces"
    plan_present = plan_path.is_file() and not plan_path.is_symlink()
    runtime_present = runtime_path.is_file() and not runtime_path.is_symlink()
    expected = 2700 * 2  # Trace and matching digest per planned trial
    found = 0
    if traces.is_dir() and not traces.is_symlink():
        found = sum(
            1
            for item in traces.iterdir()
            if item.is_file() and item.suffix in (".npz", ".sha256")
        )
    return {
        "kind": (
            "paired-panel" if plan_present or runtime_present or found else "unknown"
        ),
        "plan_metadata_present": plan_present,
        "runtime_metadata_present": runtime_present,
        "inventory": {"expected_files": expected, "observed_files": found},
        "status": "metadata_only",
        "verified": False,
    }


def diagnostic(dataset: Path | None = None) -> dict[str, Any]:
    """Collect environment facts without executing estimator or dataset source code."""
    required: dict[str, str | None] = {}
    try:
        lock = version_lock()
        required = {
            key: value
            for key, value in lock.items()
            if key not in ("python", "openfreqbench")
        }
        required_status = "available"
    except ValueError as exc:
        required_status = "missing"
        required["error"] = str(exc)
        from openfreqbench._version import __version__

        lock = {"openfreqbench": __version__}
    disk = shutil.disk_usage(Path.cwd())
    optional = _optional_versions()
    workflows: dict[str, dict[str, Any]] = {
        "synthetic": {"status": "available", "requires": []},
        "paired-panel": {
            "status": (
                "available" if optional["numba"] else "optional_dependency_missing"
            ),
            "requires": ["numba"],
        },
        "opendss": {
            "status": (
                "available" if optional["dss-python"] else "optional_dependency_missing"
            ),
            "requires": ["dss-python"],
        },
    }
    if required_status != "available":
        for workflow in workflows.values():
            workflow["status"] = "core_dependency_missing"
    result: dict[str, Any] = {
        "status": "ok" if required_status == "available" else "error",
        "python": sys.version.split()[0],
        "package": {"name": "openfreqbench", "version": lock["openfreqbench"]},
        "versions": required,
        "requirements": {"core": required_status, "optional": optional},
        "workflows": workflows,
        "hardware": {"cpu_count": os.cpu_count()},
        "threads": {name: os.environ.get(name) for name in _THREAD_VARS},
        "storage": {"free_bytes": disk.free},
        "datasets": {"synthetic": "available"},
    }
    if dataset is not None:
        result["dataset"] = _dataset_summary(dataset)
    return result


def doctor_cmd(
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Print machine-readable JSON.",
    ),
    dataset: Path | None = typer.Option(  # noqa: B008
        None,
        "--dataset",
        help="Inspect paired dataset metadata and inventory.",
    ),
) -> None:
    """Check Python, workflow requirements, compute limits, and available storage."""
    result = diagnostic(dataset)
    if json_output:
        typer.echo(json.dumps(result, sort_keys=True, separators=(",", ":")))
    else:
        console.print(f"Environment: {result['status']}")
        console.print(f"Python: {result['python']}")
        console.print(f"CPU cores: {result['hardware']['cpu_count']}")
        console.print(f"Free disk space: {result['storage']['free_bytes']} bytes")
        console.print("Core runtime packages: " + str(result["requirements"]["core"]))
        for name, workflow in result["workflows"].items():
            need = ", ".join(workflow["requires"]) or "core packages"
            console.print(f"Workflow {name}: {workflow['status']} (requires {need})")
        if dataset is not None:
            console.print(f"Dataset: metadata-only ({result['dataset']['kind']})")
    if result["status"] != "ok":
        raise typer.Exit(code=1)
