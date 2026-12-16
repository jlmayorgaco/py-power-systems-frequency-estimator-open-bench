"""Opt-in per-method measurement and versioned local run metadata."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import json
import logging
from pathlib import Path
import re
import subprocess
from threading import Lock
from time import perf_counter_ns, process_time_ns
from typing import Any

import numpy as np
import psutil

from openfreqbench import __version__
from openfreqbench.application.clock_simulation import ClockSimulationResult
from openfreqbench.profiling.sysprobe import machine_profile


def git_state(root: Path) -> dict[str, Any] | None:
    """Only identify the actual source checkout, never a wheel user's current directory."""
    if not (root / ".git").exists():
        return None

    def git(*args: str) -> str:
        return subprocess.check_output(
            ["git", "-C", str(root), *args],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5,
        ).strip()

    try:
        sha = git("rev-parse", "HEAD")
        if not re.fullmatch("[a-f0-9]{40,64}", sha):
            return None
        return {"sha": sha, "dirty": bool(git("status", "--porcelain"))}
    except (OSError, subprocess.SubprocessError):
        return None


def rng_seeds(
    *,
    project: int | None = None,
    numpy: int | None = None,
    random: int | None = None,
) -> dict[str, int | None]:
    """Record explicitly supplied seeds without changing any RNG state."""
    result = {"random": random, "numpy": numpy, "project": project}
    for name, seed in result.items():
        if seed is None:
            logging.getLogger(__name__).warning("No seed declared for %s", name)
        elif type(seed) is not int or seed < 0:
            raise ValueError("Invalid seed")
    return result


def write_run_json(
    path: Path,
    manifest: dict[str, Any],
    *,
    clock: ClockSimulationResult | None = None,
) -> None:
    """Write a new UTF-8 object. Required fields for v1 are in docs/next/run_schema.json."""
    if clock is not None:
        if "compute_model" in manifest:
            raise ValueError("Refusing to replace existing clock observations")
        manifest = {**manifest, "compute_model": clock.metadata}
    text = json.dumps(manifest, indent=2, sort_keys=True, allow_nan=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf8", newline="\n") as stream:
        stream.write(text + "\n")


class RunProfile:
    """Time one complete estimator call per method and seed, excluding scoring and file I/O."""

    def __init__(self) -> None:
        self._rows: dict[str, dict[int, tuple[int, int]]] = {}
        self._lock = Lock()

    @contextmanager
    def measure(self, method: str, seed: int) -> Iterator[None]:
        start_cpu = process_time_ns()
        start_wall = perf_counter_ns()
        yield
        elapsed = (perf_counter_ns() - start_wall, process_time_ns() - start_cpu)
        with self._lock:
            group = self._rows.setdefault(method, {})
            if seed in group:
                raise ValueError("Duplicate estimator execution during profiling")
            group[seed] = elapsed

    def save(self, folder: Path, info: dict[str, Any]) -> None:
        plan = info["plan"]
        planned = {m["id"] for m in plan["methods"]}
        if set(self._rows) != planned or any(
            set(rows) != set(plan["seeds"]) for rows in self._rows.values()
        ):
            raise ValueError("Incomplete execution timing")
        summary: dict[str, Any] = {}
        for name, rows in sorted(self._rows.items()):
            times = np.asarray([rows[s] for s in plan["seeds"]], dtype=np.float64) / 1e6
            summary[name] = {"count": len(rows)}
            for index, key in enumerate(("wall_ms", "process_cpu_ms")):
                a = times[:, index]
                unresolved = int(np.count_nonzero(a == 0))
                if unresolved:
                    summary[name][key] = {
                        "status": "below_clock_resolution",
                        "unresolved_count": unresolved,
                        **dict.fromkeys(("mean", "max", "p50", "p90", "p95", "p99")),
                    }
                    continue
                summary[name][key] = {
                    "status": "measured",
                    "unresolved_count": 0,
                    "mean": float(a.mean()),
                    "max": float(np.max(a)),
                    **{f"p{p}": float(np.percentile(a, p)) for p in (50, 90, 95, 99)},
                }
        write_run_json(
            folder / "tte_summary.json",
            {
                "schema": "ofb-tte-v1",
                "unit": "one method on one full realization",
                "workers": plan["workers"],
                "methods": summary,
            },
        )
        memory = psutil.Process().memory_info()
        write_run_json(
            folder / "run.json",
            {
                "schema": "ofb-run-v1",
                "version": __version__,
                "suite_sha256": info["plan_sha256"],
                "code_sha256": info["provenance"]["code_sha256"],
                "git": git_state(Path(__file__).resolve().parents[3]),
                "seeds": rng_seeds(
                    project=plan["master_seed"],
                    numpy=plan["master_seed"],
                ),
                "realization_seeds": plan["seeds"],
                "machine": machine_profile(),
                "rss_bytes": int(memory.rss),
                "peak_rss_bytes": getattr(memory, "peak_wset", None),
                "workers": plan["workers"],
                "engine": plan["engine"],
                "cpu_scope": "process, potentially overlapping across workers",
            },
        )
