"""Run the 230-v1 outlier study in a dedicated interpreter from a source checkout."""

from __future__ import annotations

import argparse
import csv
from functools import partial
from importlib import import_module
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np
from scripts.outlier_prony import diagnose_prony
from scripts.outlier_rls import diagnose_rls
from scripts.outlier_tkeo import diagnose_tkeo
from scripts.outlier_zcd import CHATTER_INDEX, chatter, diagnose_zcd
from threadpoolctl import threadpool_limits

import openfreqbench
from openfreqbench.application.control_audit import (
    ATOL_HZ,
    CANDIDATES,
    CASES,
    COUNT,
    EVENT,
    FS,
    Trace,
    compare,
    fixture,
)
from openfreqbench.application.panel_protocol import (
    MODULES,
    REV,
    file_sha,
    fingerprint,
    plan,
)
from openfreqbench.application.panel_signals import array_hash
from openfreqbench.runners.control_audit import (
    _historical,
    _local,
    _text_hash,
    inventory,
)
from openfreqbench.runners.panel import environment, source

METHODS = ("rls", "zcd", "tkeo", "prony")
RECORDS = (
    *CASES,
    "chatter",
    "decay",
    "near_rank",
    "noise",
    "fast_up",
    "fast_down",
    "step",
    "phase_edge",
)
RATES = dict(ramp_up=2, ramp_down=-2, composite=-2, fast_up=20, fast_down=-20)
THRESHOLD_HZ = 0.5
WINDOWS = dict(
    pre=slice(0, EVENT),
    grid_2000=slice(EVENT, EVENT + 1),
    post=slice(EVENT + 1, COUNT),
)


def record(name):
    """Use the fundamental's regular phase derivative, excluding phase impulses."""
    if name not in RECORDS:
        raise ValueError(f"Unknown case {name}")
    t, v = fixture(name if name in CASES else "nominal")
    u = np.maximum(t - t[EVENT], 0)
    ref = (
        np.full(COUNT, 59.3 if name == "off_nominal" else 60.0) + RATES.get(name, 0) * u
    )
    onset = EVENT
    if name in ("nominal", "off_nominal", "near_rank", "noise"):
        onset = None
    if name == "chatter":
        v = chatter(v)
        onset = CHATTER_INDEX
    elif name == "phase_edge":
        v[EVENT:] = np.cos(2 * np.pi * 60 * t[EVENT:] + 0.37 + (np.pi / 4 + 1e-5))
    elif name == "decay":
        v[EVENT:] += 0.15 * np.exp(-u[EVENT:] / 0.03)
    elif name == "near_rank":
        v += 1e-7 * np.cos(2 * np.pi * 93 * t)
    elif name == "noise":
        v += np.random.Generator(np.random.PCG64(22401)).standard_normal(COUNT) * (
            0.01 / np.sqrt(2)
        )
    elif name in ("fast_up", "fast_down", "step"):
        if name == "step":
            ref[EVENT:] += 1
        phase = 2 * np.pi * 60 * t + 0.37
        phase += 2 * np.pi * u if name == "step" else np.pi * RATES[name] * u**2
        v = np.cos(phase)
    return t, v, ref, onset


def support(trace):
    finite = np.isfinite(trace.hz)
    return finite if trace.valid is None else finite & trace.valid


def metrics(trace, ref, window):
    """Count each grid point as one sample slot, retaining missing support."""
    keep = support(trace)[window]
    idx = np.arange(COUNT)[window][keep]
    err = np.abs(trace.hz[idx] - ref[idx])
    present = np.isfinite(trace.hz[window])
    return dict(
        slots=len(keep),
        usable=len(err),
        nonfinite=int((~present).sum()),
        excluded_finite=int((present & ~keep).sum()),
        missing_ms=(len(keep) - len(err)) * 1000 / FS,
        median_hz=float(np.median(err)) if len(err) else None,
        p95_hz=float(np.percentile(err, 95)) if len(err) else None,
        peak_hz=float(err.max()) if len(err) else None,
        peak_index=int(idx[err.argmax()]) if len(err) else None,
        over_ms=(
            float(np.count_nonzero(err > THRESHOLD_HZ) * 1000 / FS)
            if len(err)
            else None
        ),
    )


def evaluate(folder, spec, name, case, destination):
    t, v, ref, onset = record(case)
    predict, config = _historical(folder, name, spec)
    cls = getattr(import_module("estimators." + name), spec["estimator_class"])
    factory = partial(cls, **spec["defaults"])
    left = predict(t.copy(), v.copy())
    right = _local(CANDIDATES[name], t.copy(), v.copy())
    comparison = compare(left, right)
    data = dict(
        time_s=t,
        voltage_pu=v,
        reference_hz=ref,
        p03_hz=left.hz,
        registry_hz=right.hz,
        registry_valid=right.valid,
    )
    detail = {}
    traces = {"p03": left, "registry": right}
    if name == "rls":
        detail, state, variants = diagnose_rls(factory, t, v, left.hz, right.hz)
        data.update(state)
        for key, values in variants.items():
            data[key] = values
            traces[key] = Trace(
                values,
                right.valid if key.startswith("registry_") else None,
            )
    elif name == "zcd":
        detail = diagnose_zcd(v, left.hz, right.hz, right.valid)
        if (
            detail["p03"]["output_mismatch_samples"]
            or detail["registry"]["output_mismatch_samples"]
            or detail["registry"]["validity_mismatch_samples"]
        ):
            raise ValueError(f"Crossing reconstruction diverged on {case}")
    elif name == "tkeo":
        paths = {}
        detail = diagnose_tkeo(factory, v, left.hz, right.hz, traces=paths)
        data.update(paths)
        traces.update({key: Trace(values) for key, values in paths.items()})
        for key in (
            "full_vector_vs_archived_p03",
            "registry_reference_vs_archived",
            "p03_reference_vs_full",
        ):
            if detail[key]["different"] or detail[key]["finite_mismatches"]:
                raise ValueError(f"Energy reconstruction diverged on {case} for {key}")
    elif name == "prony" and case in ("nominal", "sag", "near_rank"):
        detail = diagnose_prony(v, 2069)
        for value, actual in (
            (detail["p03"]["radius_hz"], left.hz[2069]),
            (detail["registry"]["hz"], right.hz[2069]),
        ):
            if value is None or not np.isclose(value, actual, rtol=0, atol=ATOL_HZ):
                raise ValueError(f"Prony reconstruction diverged on {case}")
    file = destination / "traces" / f"{name}-{case}.npz"
    np.savez_compressed(file, **data)
    rows = []
    joint = support(left) & support(right)
    for key, trace in traces.items():
        for window, section in WINDOWS.items():
            rows.append(
                dict(
                    method=name,
                    case=case,
                    output=key,
                    window=window,
                    scope="own",
                    **metrics(trace, ref, section),
                ),
            )
            if key in ("p03", "registry"):
                rows.append(
                    dict(
                        method=name,
                        case=case,
                        output=key,
                        window=window,
                        scope="paired",
                        **metrics(Trace(trace.hz, joint), ref, section),
                    ),
                )
    return (
        rows,
        dict(
            input_sha256=fingerprint([array_hash(t), array_hash(v)]),
            onset_index=onset,
            comparison=comparison,
            diagnostics=detail,
            file=file.relative_to(destination).as_posix(),
            sha256=file_sha(file),
        ),
        config,
    )


def run(repo, output):
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new study directory")
    runtime = environment()
    root = Path(openfreqbench.__file__).resolve().parent
    runtime["package_sha256"] = fingerprint(
        {
            f.relative_to(root).as_posix(): _text_hash(f)
            for f in sorted(root.rglob("*.py"))
        },
    )
    current = inventory()
    recipes = {
        path.name: file_sha(path)
        for path in sorted(Path(__file__).parent.glob("outlier_*.py"))
    }
    results = {}
    rows = []
    with TemporaryDirectory(prefix="ofb-230-") as tmp, threadpool_limits(limits=1):
        folder = Path(tmp).resolve()
        specs = source(repo, folder)
        settings = dict(zip(MODULES, specs, strict=True))
        output.mkdir(parents=True, exist_ok=False)
        (output / "traces").mkdir()
        sys.path.insert(0, str(folder))
        try:
            for name in METHODS:
                cases = {}
                print(f"{name} / {CANDIDATES[name]}", flush=True)
                for case in RECORDS:
                    values, cases[case], config = evaluate(
                        folder,
                        settings[name],
                        name,
                        case,
                        output,
                    )
                    rows.extend(values)
                results[name] = dict(
                    registry=current[CANDIDATES[name]],
                    p03=config,
                    p03_sha256=file_sha(folder / "estimators" / f"{name}.py"),
                    cases=cases,
                )
        finally:
            sys.path.remove(str(folder))
    csv_path = output / "metrics.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    summary = dict(
        study="230-v1",
        fs_hz=FS,
        event_grid_index=EVENT,
        samples=COUNT,
        threshold_hz=THRESHOLD_HZ,
        atol_hz=ATOL_HZ,
        p03_revision=REV,
        panel_sha256=fingerprint(plan(specs)),
        recipes=recipes,
        runtime=runtime,
        metrics_sha256=file_sha(csv_path),
        results=results,
    )
    from scripts.outlier_report import render

    render(output, rows)
    (output / "study.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paper-repo", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.paper_repo, args.output)
