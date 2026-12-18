"""Isolated replay of the registry and pinned P03 defaults for 224-v1."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
import csv
from dataclasses import asdict
from hashlib import sha256
from importlib import import_module
import inspect
import json
from multiprocessing import get_context
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np
from threadpoolctl import threadpool_limits

from openfreqbench.application.control_audit import (
    ATOL_HZ,
    CANDIDATES,
    CASES,
    COUNT,
    EVENT,
    FS,
    PROFILE,
    Array,
    Trace,
    check_inventory,
    compare,
    controls,
    fixture,
    unchanged,
)
from openfreqbench.application.panel_protocol import (
    MODULES,
    REV,
    file_sha,
    fingerprint,
    plan,
)
from openfreqbench.application.panel_signals import array_hash
from openfreqbench.estimators.monophasic.f4_data_driven._learning import (
    RandomFeatureEstimator,
)
from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.runners.panel import environment, source

Row = dict[str, Any]
Predict = Callable[[Array, Array], Trace]


def _text_hash(path: Path) -> str:
    return sha256(path.read_text(encoding="utf-8").encode()).hexdigest()


def inventory() -> dict[str, Row]:
    """Identify default configurations without instantiating learned models."""
    names = EstimatorRegistry.list_names()
    check_inventory(names)
    records = {}
    for name in names:
        cls = EstimatorRegistry.get(name)
        model: Row | None = None
        if issubclass(cls, RandomFeatureEstimator):
            model = dict(
                kind="fixed encoder and fitted readout",
                model=asdict(cls.model_spec()),
                training=asdict(cls.training_spec()),
                data=asdict(cls.data_protocol_spec()),
                independent_split="not verified",
            )
        if name == "PI_GRU":
            model = dict(
                kind="external checkpoint",
                dependency="torch",
                independent_split="unknown",
                weights="not used by 224-v1",
            )
        records[name] = dict(
            implementation=cls.__module__ + "." + cls.__name__,
            source_sha256=_text_hash(Path(inspect.getfile(cls))),
            settings=cls.default_config(),
            spec=cls.SPEC.to_dict(),
            model=model,
        )
    return records


def _local(name: str, t: Array, v: Array) -> Trace:
    est = EstimatorRegistry.build(name)
    hz = np.empty(COUNT)
    valid = np.empty(COUNT, dtype=bool)
    for i in range(COUNT):
        result = est.update(float(v[i]), float(t[i]))
        hz[i], valid[i] = result.frequency_hz, result.valid
    return Trace(hz, valid)


def _historical(folder: Path, name: str, spec: Row) -> tuple[Predict, Row]:
    module = import_module("estimators." + name)
    if Path(module.__file__ or "").resolve() != folder / "estimators" / (name + ".py"):
        raise ValueError("Unexpected implementation path")
    cls = getattr(module, spec["estimator_class"])

    def predict(t: Array, v: Array) -> Trace:
        data = cls(**spec["defaults"]).estimate(t, v)
        return Trace(np.asanyarray(data).copy())

    effective = inspect.signature(cls).bind(**spec["defaults"])
    effective.apply_defaults()
    return predict, dict(
        settings=dict(effective.arguments),
        declared_latency_samples=int(
            cls(**spec["defaults"]).structural_latency_samples(),
        ),
    )


def _predict_cases(
    predict: Predict,
    cases: dict[str, tuple[Array, Array]],
) -> tuple[dict[str, Trace], Row]:
    """Keep a failed record unavailable. Never replace a failed predictor."""
    values, failures = {}, {}
    for case in (*CASES, "repeat"):
        try:
            t, v = cases["nominal" if case == "repeat" else case]
            values[case] = predict(t.copy(), v.copy())
        except Exception as exc:
            failures[case] = type(exc).__name__ + ": " + str(exc)[:200]
    checks = {}
    for name in ("repeat", "phase_step", "sag"):
        checks[name] = (
            unchanged(
                values["nominal"],
                values[name],
                COUNT if name == "repeat" else EVENT,
            )
            if name in values and "nominal" in values
            else None
        )
    return values, dict(checks=checks, failures=failures)


def _assess(
    folder: Path,
    module: str,
    candidate: str,
    predict: Predict,
    identity: str,
) -> tuple[list[Row], Row]:
    cases = {name: fixture(name) for name in CASES}
    p03, left = _predict_cases(predict, cases)
    local, right = _predict_cases(lambda t, v: _local(candidate, t, v), cases)
    rows: list[Row] = []
    for case in CASES:
        t, v = cases[case]
        row = dict(
            profile=PROFILE,
            module=module,
            registry_id=candidate,
            pair_sha256=identity,
            case=case,
            input_sha256=fingerprint([array_hash(t), array_hash(v)]),
            atol_hz=ATOL_HZ,
        )
        data: Row = dict(time_s=t, voltage_pu=v)
        if case in p03:
            data["p03_hz"] = p03[case].hz
        if case in local:
            if local[case].valid is None:
                raise ValueError("Missing registry validity")
            data.update(registry_hz=local[case].hz, registry_valid=local[case].valid)
        if case in p03 and case in local:
            row.update(compare(p03[case], local[case]))
        else:
            row.update(result="unavailable")
        if "p03_hz" in data and "registry_hz" in data:
            index = row["peak_index"]
            if index is not None:
                row.update(
                    p03_at_peak_hz=float(data["p03_hz"][index]),
                    registry_at_peak_hz=float(data["registry_hz"][index]),
                    registry_valid_at_peak=bool(data["registry_valid"][index]),
                )
        row.update(
            p03_failure=left["failures"].get(case, ""),
            registry_failure=right["failures"].get(case, ""),
        )
        trace = "traces/" + module + "-" + case + ".npz"
        np.savez_compressed(folder / trace, **data)
        row.update(trace=trace, trace_sha256=file_sha(folder / trace))
        rows.append(row)
    repeat_hash = None
    if "repeat" in p03 and "repeat" in local:
        valid = local["repeat"].valid
        if valid is None:
            raise ValueError("Missing registry validity for nominal repeat")
        repeat = folder / f"repeat-{module}.npz"
        np.savez_compressed(
            repeat,
            p03_hz=p03["repeat"].hz,
            registry_hz=local["repeat"].hz,
            registry_valid=valid,
        )
        repeat_hash = file_sha(repeat)
    complete = (
        all(r["result"] != "unavailable" and r.get("joint_valid_post", 0) for r in rows)
        and all(left["checks"].values())
        and all(right["checks"].values())
    )
    decision = "review" if complete else "incomplete"
    if complete and any(r["result"] == "different" for r in rows):
        decision = "different"
    return rows, dict(
        registry_id=candidate,
        pair_sha256=identity,
        p03=left,
        registry=right,
        decision=decision,
        complete=complete,
        repeat_sha256=repeat_hash,
    )


def _run(repo: Path, output: Path) -> int:
    controls()
    registry = inventory()
    runtime = environment()
    root = Path(__file__).resolve().parents[1]
    runtime["source_files"] = {
        f.relative_to(root).as_posix(): _text_hash(f)
        for f in sorted(root.rglob("*.py"))
    }
    runtime["package_sha256"] = fingerprint(runtime["source_files"])
    with TemporaryDirectory(prefix="ofb-audit-") as tmp, threadpool_limits(limits=1):
        folder = Path(tmp).resolve()
        specs = source(repo, folder)
        settings = dict(zip(MODULES, specs, strict=True))
        historical = {
            name: {
                **spec,
                "source_sha256": file_sha(folder / "estimators" / f"{name}.py"),
            }
            for name, spec in settings.items()
        }
        output.mkdir(parents=True, exist_ok=False)
        (output / "traces").mkdir()
        pairs: dict[str, Row] = {}
        rows: list[Row] = []
        sys.path.insert(0, str(folder))
        try:
            for name, candidate in CANDIDATES.items():
                if candidate is None:
                    pairs[name] = dict(registry_id=None, decision="unpaired")
                    continue
                identity = fingerprint(
                    [
                        PROFILE,
                        historical[name],
                        registry[candidate],
                        runtime["package_sha256"],
                    ],
                )
                predict, metadata = _historical(folder, name, settings[name])
                print(f"{name} / {candidate}", flush=True)
                records, pairs[name] = _assess(
                    output,
                    name,
                    candidate,
                    predict,
                    identity,
                )
                pairs[name]["p03"].update(metadata)
                pairs[name]["registry"]["declared_latency_samples"] = int(
                    EstimatorRegistry.build(candidate).structural_latency_samples(),
                )
                rows.extend(records)
        finally:
            sys.path.remove(str(folder))
    summary = dict(
        profile=PROFILE,
        p03_revision=REV,
        panel_sha256=fingerprint(plan(specs)),
        time="s, same sample, no shift",
        fs_hz=FS,
        nominal_hz=60,
        samples=COUNT,
        event_index=EVENT,
        voltage="phase A peak pu",
        atol_hz=ATOL_HZ,
        runtime=runtime,
        registry=registry,
        historical=historical,
        pairs=pairs,
        hash_policy="registry and package use UTF-8 with LF, P03 uses Git blob bytes",
    )
    (output / "audit.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    with (output / "comparison.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            list(dict.fromkeys(k for row in rows for k in row)),
        )
        writer.writeheader()
        writer.writerows(rows)
    return sum(not record.get("complete", True) for record in pairs.values())


def run_audit(repo: Path, output: Path) -> int:
    """Keep the legacy module namespace and native thread pools in a fresh process."""
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new audit directory")
    with ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn")) as pool:
        return pool.submit(_run, repo.resolve(), output.resolve()).result()
