"""Execute the paired 40-case protocol with pinned external implementations."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
import importlib
from importlib.metadata import version
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
from typing import Any

import numpy as np
from threadpoolctl import threadpool_info, threadpool_limits

from openfreqbench.application.panel_protocol import (
    MODULES,
    REV,
    SETTINGS_HASH,
    SOURCE_HASH,
    checkpoint_id,
    file_sha,
    fingerprint,
    plan,
)
from openfreqbench.application.panel_signals import (
    BLOCKS,
    CONDITIONS,
    array_hash,
    generate,
)


def environment() -> dict[str, Any]:
    try:
        importlib.import_module("numba")
        importlib.import_module("scipy.linalg")
    except (ImportError, AttributeError, OSError) as exc:
        raise ValueError(
            "Install compatible panel dependencies with python -m pip install 'openfreqbench[panel]' or install '.[panel]' from source",
        ) from exc
    return {
        "python": platform.python_version(),
        "machine": platform.machine(),
        "system": platform.system(),
        "versions": {
            name: version(name)
            for name in ("numpy", "scipy", "numba", "llvmlite", "threadpoolctl")
        },
        "libraries": [
            [entry.get(key) for key in ("internal_api", "version", "architecture")]
            for entry in threadpool_info()
            if entry.get("user_api") == "blas"
        ],
    }


def source(repo: Path, folder: Path) -> list[dict[str, Any]]:
    def git(*cmd: str) -> bytes:
        try:
            return subprocess.check_output(
                ["git", "-C", str(repo), *cmd],
                stderr=subprocess.PIPE,
            )
        except (subprocess.CalledProcessError, FileNotFoundError) as exc:
            raise ValueError(
                f"Supply a paper-P03 Git checkout with commit {REV}. A shallow checkout may lack the commit.",
            ) from exc

    raw = git("show", REV + ":tests/montecarlo/outputs/benchmark_full_report.json")
    records = json.loads(raw)["run_specs"]
    specs = [
        {k: r[k] for k in ("estimator", "estimator_class", "defaults")}
        for r in records
        if r["scenario"] == "IBR_Multi_Event"
    ]
    if fingerprint(specs) != SETTINGS_HASH:
        raise ValueError("Unexpected method settings")
    target = folder / "estimators"
    target.mkdir()
    tree = (
        git("ls-tree", "-r", "--name-only", REV, "src/estimators").decode().splitlines()
    )
    for path in tree:
        if path.endswith(".py"):
            (target / Path(path).name).write_bytes(git("show", REV + ":" + path))
    if fingerprint({f.name: file_sha(f) for f in target.glob("*.py")}) != SOURCE_HASH:
        raise ValueError("Unexpected implementation identity")
    return specs


# Process-local snapshots for the three costly causal sliding decompositions.
# Each estimator consumes the identical pre-event voltage exactly once. Branch
# from a deep copy of its state, including its absolute stride counters.
_prefix: dict[str, tuple[bytes, Any, np.ndarray[Any, Any]]] = {}


def _as_frequency(raw: Any) -> np.ndarray[Any, Any]:
    if np.ma.isMaskedArray(raw):
        raise ValueError("Expected an explicit finite array, not a mask")
    return np.asarray(raw)


def _predict(
    index: int,
    estimator: Any,
    kwargs: dict[str, Any],
    t: np.ndarray[Any, Any],
    v: np.ndarray[Any, Any],
) -> np.ndarray[Any, Any]:
    name = MODULES[index]
    if name not in ("prony", "koopman", "esprit") or len(t) != 8001:
        return _as_frequency(estimator(**kwargs).estimate(t.copy(), v.copy()))
    key = v[:3000].tobytes()
    stored = _prefix.get(name)
    if stored is None or stored[0] != key:
        original = estimator(**kwargs)
        initial = _as_frequency(original.estimate(t[:3000].copy(), v[:3000].copy()))
        _prefix[name] = (key, original, initial.copy())
    _, state, history = _prefix[name]
    continuation = _as_frequency(deepcopy(state).step_vectorized(v[3000:].copy()))
    return np.concatenate((history, continuation))


def _run(job: tuple[str, int, str, str]) -> str:
    root, block, case, identity = job
    folder = Path(root)
    path = folder / "traces" / f"{case}-{block:02}.npz"
    stamp = path.with_suffix(".sha256")
    if any(
        path.with_suffix(ext).is_symlink()
        for ext in (".sha256", ".npz", ".partial", ".stamp")
    ):
        raise ValueError(f"Unexpected checkpoint link for {path.name}")
    if stamp.exists():
        from openfreqbench.io.panel import read_record

        read_record(folder, case, block, identity)
        return path.name
    t, v, f, phi = generate(case, block)
    values = np.full((len(MODULES), len(t)), np.nan)
    failures = []
    for i, (estimator, kwargs) in enumerate(_classes):
        try:
            raw = _predict(i, estimator, kwargs, t, v)
            if raw.shape != f.shape or raw.dtype.kind not in "iuf":
                raise ValueError("Invalid method output")
            values[i] = np.where(np.isfinite(raw), raw, np.nan)
            failures.append("" if np.isfinite(values[i]).any() else "unavailable")
        except Exception as exc:
            failures.append(type(exc).__name__)
    tmp = path.with_suffix(".partial")
    with tmp.open("wb") as stream:
        np.savez(
            stream,
            case=case,
            block=block,
            time=t,
            voltage=v,
            reference=f,
            phase=phi,
            predictions=values,
            failures=np.asarray(failures),
            input_sha256=array_hash(v),
            protocol=identity,
        )
    tmp.replace(path)
    side = path.with_suffix(".stamp")
    side.write_text(identity + " " + file_sha(path), encoding="ascii")
    side.replace(stamp)
    return path.name


_classes: list[tuple[Any, dict[str, Any]]] = []


def _init(folder: str, specs: list[dict[str, Any]]) -> None:
    sys.path.insert(0, folder)
    threadpool_limits(limits=1)
    _classes.clear()
    _prefix.clear()
    for mod, spec in zip(MODULES, specs, strict=True):
        implementation = importlib.import_module("estimators." + mod)
        if (
            Path(implementation.__file__ or "").resolve().parent
            != Path(folder) / "estimators"
        ):
            raise ValueError("Unexpected module path")
        _classes.append(
            (getattr(implementation, spec["estimator_class"]), spec["defaults"]),
        )


def run_panel(repo: Path, output: Path, workers: int = 4) -> None:
    """Reuse only verified checkpoints. Run estimators in disposable worker processes."""
    if not 1 <= workers <= 16:
        raise ValueError("Expected 1..16 workers")
    runtime = environment()
    runtime["adapter_sha256"] = fingerprint(
        [
            Path(__file__).read_text(encoding="utf-8"),
            Path(generate.__code__.co_filename).read_text(encoding="utf-8"),
        ],
    )
    if output.is_symlink() or (output / "traces").is_symlink():
        raise ValueError("Expected a local campaign directory")
    output = output.resolve()
    with tempfile.TemporaryDirectory(prefix="ofb-panel-") as tmp:
        specs = source(repo, Path(tmp))
        contract = plan(specs)
        identity = fingerprint(contract)
        output.mkdir(parents=True, exist_ok=True)
        meta = output / "plan.json"
        runtime_file = output / "runtime.json"
        if meta.exists():
            if (
                runtime_file.is_symlink()
                or meta.is_symlink()
                or not runtime_file.is_file()
                or json.loads(runtime_file.read_bytes()) != runtime
            ):
                raise ValueError(
                    "Runtime differs from the original. Choose a new output directory",
                )
            if fingerprint(json.loads(meta.read_bytes())) != identity:
                raise ValueError("Changed plan")
        elif any(output.iterdir()):
            raise ValueError("Expected a new or matching output directory")
        else:
            runtime_file.write_text(json.dumps(runtime, indent=2), encoding="utf-8")
            with meta.open("x", encoding="utf-8") as stream:
                json.dump(contract, stream, indent=2)
        (output / "traces").mkdir(exist_ok=True)
        checkpoint = checkpoint_id(identity, runtime)
        tasks = [
            (str(output), j, c, checkpoint) for j in range(BLOCKS) for c in CONDITIONS
        ]
        print(f"Frozen {identity}, {len(tasks)} records", flush=True)
        with ProcessPoolExecutor(
            workers,
            initializer=_init,
            initargs=(tmp, specs),
        ) as pool:
            for i, item in enumerate(pool.map(_run, tasks), 1):
                if i % 45 == 0 or i <= 2:
                    print(f"{i}/{len(tasks)} {item}", flush=True)
