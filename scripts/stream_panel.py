"""Common input and support contract for the follow-up studies on paired-209-v1."""

from __future__ import annotations

import csv
from dataclasses import dataclass
import json
from pathlib import Path

import numpy as np

from openfreqbench.application.panel_protocol import MODULES, file_sha
from openfreqbench.application.panel_signals import (
    BLOCKS,
    EVENT,
    FS,
    PRIMARY,
    array_hash,
    generate,
)

PROFILE = "be814405961fb38116474f87a82a48fbf7d7a1b6496b9bbebbd7e80a2036464f"
POST = slice(EVENT + 1, None)
LENGTH = EVENT + 5001
MIN_SHARED = 4750


@dataclass
class Output:
    hz: np.ndarray
    valid: np.ndarray
    fresh: np.ndarray | None = None

    def check(self):
        if self.hz.shape != (LENGTH,) or not np.isfinite(self.hz).all():
            raise ValueError("Incomplete or nonfinite numeric delivery")
        for mask in [self.valid, self.fresh]:
            if mask is not None and (
                mask.shape != self.hz.shape or mask.dtype.kind != "b"
            ):
                raise ValueError("Invalid sample mask")


def checked_input(directory: Path, case: str, block: int, name: str):
    path = directory / f"{case}-{block:02d}.npz"
    protocol, digest = path.with_suffix(".sha256").read_text(encoding="ascii").split()
    if protocol != PROFILE or file_sha(path) != digest:
        raise ValueError(f"Unverified trace {path.name}")
    t, v, ref, _ = generate(case, block)
    key = array_hash(v)
    with np.load(path, allow_pickle=False) as archive:
        if (
            str(archive["protocol"]) != PROFILE
            or str(archive["input_sha256"]) != key
            or str(archive["case"]) != case
            or int(archive["block"]) != block
        ):
            raise ValueError("Unexpected record identity")
        for field, expected in (("time", t), ("voltage", v), ("reference", ref)):
            np.testing.assert_array_equal(archive[field], expected)
        i = MODULES.index(name)
        if str(archive["failures"][i]):
            raise ValueError(f"Historical failure in {path.name}")
        hz = archive["predictions"][i]
    return v, ref, key, hz


def freshness(mask):
    """Age is measured at delivery. Never initialized values have no age."""
    index = np.arange(len(mask))
    last = np.maximum.accumulate(np.where(mask, index, -1))
    age = np.where(last >= 0, index - last, -1)
    return age


def errors(delta, mask):
    absolute = np.abs(delta[mask])
    return dict(
        n=len(absolute),
        missing_ms=(len(mask) - len(absolute)) * 1000 / FS,
        rmse_hz=float(np.sqrt(np.mean(absolute**2))) if len(absolute) else None,
        median_hz=float(np.median(absolute)) if len(absolute) else None,
        p95_hz=float(np.percentile(absolute, 95)) if len(absolute) else None,
        peak_hz=float(absolute.max()) if len(absolute) else None,
        over_ms=(
            float(np.count_nonzero(absolute > 0.5) * 1000 / FS)
            if len(absolute)
            else None
        ),
    )


def score(case, block, key, ref, outputs):
    for stream in outputs.values():
        stream.check()
    common = np.logical_and.reduce([s.valid[POST] for s in outputs.values()])
    rows = []
    for method, stream in outputs.items():
        delta = (stream.hz - ref)[POST]
        valid = stream.valid[POST]
        fresh = stream.fresh
        age = freshness(fresh)[POST] if fresh is not None else None
        active = age[age >= 0] if age is not None else []
        accepted = np.flatnonzero(fresh) if fresh is not None else []
        availability = np.flatnonzero(stream.valid)
        paired = errors(delta, common)
        row = dict(
            case=case,
            block=block,
            input_sha256=key,
            method=method,
            first_valid=int(availability[0]) if len(availability) else None,
            first_fresh=int(accepted[0]) if len(accepted) else None,
            uninitialized=int((age < 0).sum()) if age is not None else None,
            held=int((age > 0).sum()) if age is not None else None,
            max_age_ms=float(np.max(active) * 1000 / FS) if len(active) else None,
            numeric_rmse_hz=float(np.sqrt(np.mean(delta**2))),
            common_n=paired["n"],
            paired_rmse_hz=paired["rmse_hz"] if paired["n"] >= MIN_SHARED else None,
            **errors(delta, valid),
        )
        if fresh is not None:
            row.update({"fresh_" + k: v for k, v in errors(delta, fresh[POST]).items()})
        rows.append(row)
    return rows


def table(path, rows):
    with path.open("w", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            list(dict.fromkeys(k for row in rows for k in row)),
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(rows)


def summarize(rows, methods, folder):
    """Withhold the full paired contrast on a single incomplete planned trial."""
    if len({r["input_sha256"] for r in rows}) != BLOCKS * len(PRIMARY):
        raise ValueError("Missing or repeated inputs")
    index = {(r["block"], r["case"], r["method"]): r for r in rows}
    if len(index) != len(rows) or len(rows) != BLOCKS * len(PRIMARY) * len(methods):
        raise ValueError("Incomplete or duplicate matrix")
    paired = all(r["common_n"] >= MIN_SHARED for r in rows)

    def matrix(field):
        return np.asarray(
            [
                [[index[b, c, m][field] for m in methods] for c in PRIMARY]
                for b in range(BLOCKS)
            ],
            dtype=float,
        )

    numeric = matrix("numeric_rmse_hz")
    effects = matrix("paired_rmse_hz")
    mean = numeric.mean(axis=0)
    conditions = [
        dict(case=case, **dict(zip(methods, values, strict=True)))
        for case, values in zip(PRIMARY, mean, strict=True)
    ]
    table(folder / "conditions.csv", conditions)
    rng = np.random.default_rng(2092026)
    samples = rng.integers(0, BLOCKS, size=(10_000, BLOCKS))
    contrasts = []
    for j, method in enumerate(methods):
        for i, base in enumerate(methods[:j]):
            row = dict(
                method=method,
                reference=base,
                eligible=paired,
                delta_hz=None,
                mcse_hz=None,
                low95_hz=None,
                high95_hz=None,
            )
            if paired:
                diff = (effects[:, :, j] - effects[:, :, i]).mean(axis=1)
                lo, hi = np.percentile(diff[samples].mean(axis=1), [2.5, 97.5])
                row.update(
                    delta_hz=float(diff.mean()),
                    mcse_hz=float(diff.std(ddof=1) / np.sqrt(BLOCKS)),
                    low95_hz=float(lo),
                    high95_hz=float(hi),
                )
            contrasts.append(row)
    table(folder / "contrasts.csv", contrasts)
    table(folder / "trials.csv", rows)
    return dict(
        protocol=PROFILE,
        blocks=BLOCKS,
        conditions=len(PRIMARY),
        window="(0,500] ms",
        methods=methods,
        threshold_hz=0.5,
        min_shared_samples=MIN_SHARED,
        min_observed=int(min(r["common_n"] for r in rows)),
        paired_eligible=paired,
        numeric_mean_rmse_hz=dict(
            zip(methods, mean.mean(axis=0).tolist(), strict=True),
        ),
        paired_mean_rmse_hz=(
            dict(zip(methods, effects.mean(axis=(0, 1)).tolist(), strict=True))
            if paired
            else None
        ),
    )


def seal(folder, summary):
    summary["tables"] = {p.name: file_sha(p) for p in sorted(folder.glob("*.csv"))}
    (folder / "summary.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n",
        encoding="utf8",
    )
