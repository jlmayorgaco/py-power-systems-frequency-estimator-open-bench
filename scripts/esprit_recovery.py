"""Compare instrumented ESPRIT policies with the unchanged P03 control (#229).

This script is a numerical experiment. It does not register an estimator or patch
a stored prediction. The input to replay is one causal voltage record at 10 kHz.
"""

from __future__ import annotations

import argparse
import csv
from importlib import import_module
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy import linalg
from threadpoolctl import threadpool_limits

from openfreqbench.application.panel_protocol import MODULES, fingerprint, plan
from openfreqbench.application.panel_signals import FS, array_hash, generate
from openfreqbench.runners.panel import environment, source

N, HOP, ROWS = 167, 10, 83
COLS = N + 1 - ROWS
RESIDUAL_LIMIT, PROJECTOR_LIMIT, FREQUENCY_LIMIT = 1e-10, 1e-8, 1e-7
POLICY = "esprit-229-v1"
Array = NDArray[np.float64]
Row = dict[str, Any]


def decompose(matrix: Array, driver: str) -> tuple[Array, Array, Array]:
    """Use an explicit LAPACK routine. A missing driver is not nonconvergence."""
    return linalg.svd(
        matrix,
        full_matrices=False,
        lapack_driver=driver,
        check_finite=True,
    )


def _independent(h: Array, u: Array, frequency: float) -> tuple[float, float]:
    """Check a recovered two-dimensional signal space with a separate solver."""
    _, vectors = np.linalg.eigh(h @ h.T)
    basis = vectors[:, -2:]
    distance = np.linalg.norm(u @ u.T - basis @ basis.T, "fro")
    q, r = np.linalg.qr(basis[:-1])
    shift = np.linalg.solve(r, q.T @ basis[1:])
    # A conjugate pole pair has trace 2 r cos(theta) and determinant r^2.
    radius2 = float(np.linalg.det(shift))
    if radius2 <= 0:
        raise np.linalg.LinAlgError("nonpositive determinant")
    cosine = float(np.trace(shift)) / (2 * np.sqrt(radius2))
    if abs(cosine) >= 1:
        raise np.linalg.LinAlgError("not a complex pair")
    hz = FS * np.arccos(cosine) / (2 * np.pi)
    return float(distance), float(abs(hz - frequency))


def _window(frame: Array, row: Row, retry: bool) -> float:
    """Return a frequency or an explicit gap. Only SVD nonconvergence is retried."""
    if not np.isfinite(frame).all():
        row.update(stage="input")
        return np.nan
    if abs(frame[-1]) <= 1e-4:
        row.update(status="gated", stage="gate")
        return np.nan
    h = np.lib.stride_tricks.sliding_window_view(frame, COLS).copy()
    row.update(driver="gesdd", stage="svd")
    try:
        try:
            u, s, vh = decompose(h, "gesdd")
        except np.linalg.LinAlgError as exc:
            row.update(primary_failed=True, primary_error=str(exc))
            if not retry:
                return np.nan
            row.update(driver="gesvd")
            u, s, vh = decompose(h, "gesvd")
    except np.linalg.LinAlgError as exc:
        row.update(error=str(exc))
        return np.nan
    except (ValueError, ImportError, OSError, RuntimeError) as exc:
        row.update(stage="backend", error=str(exc))
        return np.nan
    if not all(np.isfinite(x).all() for x in (u, s, vh)):
        row.update(error="nonfinite decomposition")
        return np.nan
    row.update(stage="rank")
    if s[1] <= max(h.shape) * np.finfo(float).eps * s[0]:
        return np.nan
    basis = u[:, :2]
    try:
        row.update(stage="subspace")
        shift, _, rank, _ = np.linalg.lstsq(basis[:-1], basis[1:], rcond=1e-6)
        if rank != 2:
            row.update(stage="rank")
            return np.nan
        poles = np.linalg.eigvals(shift.astype(complex))
        row.update(stage="frequency")
        hz = float(np.max(np.abs(np.angle(poles)))) * FS / (2 * np.pi)
        if not 40 < hz < 80:
            row.update(rejected_hz=hz if np.isfinite(hz) else None)
            return np.nan
        if row["primary_failed"]:
            row.update(stage="subspace")
            residual = float(np.linalg.norm((u * s) @ vh - h) / np.linalg.norm(h))
            distance, gap = _independent(h, basis, hz)
            row.update(
                relative_residual=residual,
                projector_distance=distance,
                frequency_check_hz=gap,
            )
            if not (
                residual <= RESIDUAL_LIMIT
                and distance <= PROJECTOR_LIMIT
                and gap <= FREQUENCY_LIMIT
            ):
                row.update(error="independent recovery checks failed")
                return np.nan
    except (ValueError, np.linalg.LinAlgError, FloatingPointError) as exc:
        row.update(error=str(exc))
        return np.nan
    row.update(
        status="recovered" if row["primary_failed"] else "primary",
        stage="svd" if row["primary_failed"] else "",
        hz=hz,
    )
    return hz


def replay(voltage: Array, *, retry: bool) -> tuple[Array, list[Row]]:
    """Evaluate fixed windows with an absolute clock, retaining every attempted update."""
    if np.ma.isMaskedArray(voltage) or voltage.ndim != 1 or voltage.dtype.kind != "f":
        raise ValueError("Expected one floating point voltage channel")
    voltage = np.asarray(voltage, dtype=np.float64)
    output = np.full(len(voltage), np.nan)
    events = []
    latest = np.nan
    for i, value in enumerate(voltage):
        if not np.isfinite(value):
            latest = np.nan
        if i + 1 >= N and (i + 1) % HOP == 0:
            row: Row = dict(
                sample=i,
                first=i + 1 - N,
                rows=ROWS,
                columns=COLS,
                hop=HOP,
                status="failed",
                stage="",
                driver="",
                primary_failed=False,
            )
            hz = _window(voltage[i + 1 - N : i + 1], row, retry)
            if row["status"] != "gated":
                latest = hz
            events.append(row)
        output[i] = latest
    return output, events


def cases() -> dict[str, tuple[Array, Array, Array]]:
    """Two controls and the two historical failures, with unchanged trial inputs."""
    t = np.arange(8001) / FS
    data = {"tone": (t, np.cos(2 * np.pi * 60.3 * t + 0.37), np.full_like(t, 60.3))}
    for case, block in (("F26", 0), ("N03", 14), ("N03", 47)):
        clock, v, f, _ = generate(case, block)
        data[f"{case}-{block:02}"] = (clock, v, f)
    return data


def _metrics(hz: Array, reference: Array, mask: NDArray[np.bool_]) -> Row:
    error = hz[mask] - reference[mask]
    return dict(
        n=len(error),
        rmse_hz=float(np.sqrt(np.mean(error**2))) if len(error) else None,
        peak_hz=float(np.max(np.abs(error))) if len(error) else None,
    )


def _record(
    t: Array,
    v: Array,
    f: Array,
    original: Any,
    settings: Row,
    label: str,
    output: Path,
) -> tuple[Row, list[Row]]:
    results: dict[str, Array] = {}
    rows = []
    record: Row = dict(input_sha256=array_hash(v), samples=len(v), methods={})
    for name in ("p03", "primary", "retry"):
        started = perf_counter()
        failure = ""
        events: list[Row] = []
        if name == "p03":
            try:
                hz = original(**settings).estimate(t.copy(), v.copy())
                if hz.shape != v.shape:
                    raise RuntimeError("Unexpected P03 dimensions")
            except (ValueError, np.linalg.LinAlgError) as exc:
                hz = np.full_like(v, np.nan)
                failure = f"{type(exc).__name__}: {exc}"
        else:
            hz, events = replay(v, retry=name == "retry")
        elapsed = perf_counter() - started
        results[name] = hz
        record["methods"][name] = dict(
            seconds=elapsed,
            failure=failure,
            available=_metrics(hz, f, np.isfinite(hz)),
            primary_failures=(
                sum(e["primary_failed"] for e in events) if events else None
            ),
            recovered=(
                sum(e["status"] == "recovered" for e in events) if events else None
            ),
            unavailable_windows=(
                sum(e["status"] == "failed" for e in events) if events else None
            ),
        )
        for event in events:
            i = event["sample"]
            rows.append(
                dict(
                    case=label,
                    method=name,
                    **event,
                    reference_end_hz=float(f[i]),
                    delivered_hz=float(hz[i]) if np.isfinite(hz[i]) else None,
                ),
            )
    # Compute two paired contrasts, never scoring a fabricated P03 output.
    for name in ("p03", "primary"):
        other, retry = results[name], results["retry"]
        common = np.isfinite(other) & np.isfinite(retry)
        gained = np.isfinite(retry) & ~np.isfinite(other)
        record[name + "_vs_retry"] = dict(
            original=_metrics(other, f, common),
            candidate=_metrics(retry, f, common),
            max_gap_hz=(
                float(np.max(np.abs(other[common] - retry[common])))
                if common.any()
                else None
            ),
            gained=int(gained.sum()),
            gained_metrics=_metrics(retry, f, gained),
            lost=int((np.isfinite(other) & ~np.isfinite(retry)).sum()),
        )
    np.savez_compressed(
        output / f"{label}.npz",
        time_s=t,
        voltage_pu=v,
        reference_hz=f,
        **results,
    )
    return record, rows


def experiment(repo: Path, output: Path) -> None:
    """Run once in a dedicated interpreter using trusted, digest-checked source."""
    from openfreqbench.application.panel_protocol import file_sha

    summary: Row = dict(
        policy=POLICY,
        methods={
            "p03": "209-v1/esprit",
            "primary": POLICY + "/gesdd",
            "retry": POLICY + "/gesdd-gesvd",
        },
        limits=dict(
            reconstruction=RESIDUAL_LIMIT,
            projector=PROJECTOR_LIMIT,
            frequency_hz=FREQUENCY_LIMIT,
        ),
        fs_hz=FS,
        window=N,
        hop=HOP,
        threads=1,
        code_sha256=file_sha(Path(__file__)),
        runtime=environment(),
        cases={},
    )
    ledger: list[Row] = []
    with TemporaryDirectory(prefix="esprit-") as tmp, threadpool_limits(limits=1):
        folder = Path(tmp).resolve()
        specs = source(repo, folder)
        summary["panel_sha256"] = fingerprint(plan(specs))
        summary["p03_source_sha256"] = file_sha(folder / "estimators" / "esprit.py")
        spec = specs[MODULES.index("esprit")]
        sys.path.insert(0, str(folder))
        try:
            module = import_module("estimators.esprit")
            if (
                Path(module.__file__ or "").resolve()
                != folder / "estimators" / "esprit.py"
            ):
                raise ValueError("Unexpected P03 source")
            original = getattr(module, spec["estimator_class"])
            config = spec["defaults"]
            summary["settings"] = config
            if (original(**config).N, config["execution_stride"]) != (N, HOP):
                raise ValueError("Historical geometry changed")
            data = cases()
            t, v, _ = data["tone"]
            original(**config).estimate(t[:400].copy(), v[:400].copy())
            replay(v[:400], retry=True)
            output.mkdir(parents=True, exist_ok=False)
            for label, (clock, voltage, reference) in data.items():
                result, rows = _record(
                    clock,
                    voltage,
                    reference,
                    original,
                    config,
                    label,
                    output,
                )
                summary["cases"][label] = result
                ledger.extend(rows)
        finally:
            sys.path.remove(str(folder))
    with (output / "windows.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            list(dict.fromkeys(k for row in ledger for k in row)),
        )
        writer.writeheader()
        writer.writerows(ledger)
    (output / "summary.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    print(output / "summary.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--p03",
        type=Path,
        required=True,
        help="Trusted P03 Git checkout",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=Path,
        required=True,
        help="New experiment folder",
    )
    args = parser.parse_args()
    experiment(args.p03, args.output)
