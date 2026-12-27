"""Acquisition errors with the event off the sampling grid, protocol 282-v2.

The v1 modules are imported and never changed. Only the event position, the loss
bursts and the noise levels are new here.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import partial
import hashlib
import json
from pathlib import Path
import time
from typing import Any

import numpy as np
import pandas as pd
from scripts.acquisition282 import (
    EVENT,
    FS,
    Acquisition,
    Array,
    Mask,
    N,
    clock_offset,
    estimates,
    labels,
    observed_mask,
    quantize,
    repair,
    rising,
    waveform,
)
from scripts.acquisition282_report import METHODS, analytic_checks, score
from scripts.acquisition282_supplement import SHORT, TABLE_ROWS, spanish
from scripts.noise225 import noise_record, phase_draw
from scripts.noise225_report import WINDOWS, validate_seeds
from scripts.tracking271 import crossing

from openfreqbench.io.trace_store import file_hash, new_directory, write_json

DOCS = Path(__file__).resolve().parents[1] / "docs/next"
PROTOCOL = DOCS / "protocols/acquisition282-v2.json"
PROTOCOL_SHA256 = "0c83b11089d349c6b68fbca832033b38d1a03c0c560dfc91ce134bed7bb36b69"
EVIDENCE = DOCS / "evidencia/acquisition282-v2"
MANIFEST_SHA256 = "f540ecd7ea0bb9af4598303a4d6312eaf6a1795e587277303a9f2e71e03eb1b4"
COMMITTED = (
    "analytic.csv",
    "applied.csv",
    "blocks.csv.gz",
    "grid_comparison.csv",
    "headline.csv",
    "outlier_effects.csv",
    "outliers.csv",
    "primary.csv.gz",
    "result.json",
)
# Every window of every cell. Too large to commit, so only its hash is recorded.
UNCOMMITTED = "summary.csv.gz"
V1 = DOCS / "evidencia/acquisition282"
V1_SUPPLEMENT = DOCS / "evidencia/acquisition282-suplemento"
POSITION_STREAM, BURST_STREAM = 3, 4
SIGNAL = ["position", "nominal_hz", "severity", "noise", "snr_db"]
CELL = [*SIGNAL, "condition", "method"]
SCORES = (
    "expected",
    "available",
    "common",
    "eligible",
    "rmse",
    "rmse_baseline",
    "bias_change",
    "rmse_change",
    "change_rms",
)
APPLIED = ("side_changes", "lost_fraction", "clipped_fraction", "input_change_rms_pu")
CLOCK = ("jitter_1us", "jitter_10us", "drift_100ppm", "drift_-100ppm")
STORED = (*CLOCK, "loss_1pct_hold", "burst_1ms_hold", "burst_5ms_hold")
Row = dict[str, Any]
Key = tuple[Any, ...]


@dataclass(frozen=True)
class Condition:
    """A v1 chain, plus the mean burst length when the loss is a Markov chain."""

    chain: Acquisition
    burst_mean_samples: float | None = None


def load_protocol(path: Path = PROTOCOL) -> Row:
    text = path.read_text(encoding="utf8")
    if hashlib.sha256(text.encode()).hexdigest() != PROTOCOL_SHA256:
        raise ValueError("Protocol acquisition-282-v2 changed")
    p = json.loads(text)
    validate_seeds(p)
    return dict(p)


def condition(p: Row, name: str) -> Condition:
    raw = dict(p["conditions"][name])
    burst = raw.pop("burst_mean_samples", None)
    chain = Acquisition(
        adc_range_pu=p["adc_range_pu"],
        linear_delay_samples=p["linear_delay_samples"],
        **raw,
    )
    return Condition(chain, burst)


def event_fraction(position: str, identity: list[int]) -> float:
    """Distance from sample 3000 to the event, in samples."""
    if position == "random":
        return float(np.random.default_rng([*identity, POSITION_STREAM]).random())
    return {"grid": 0.0, "mid": 0.5}[position]


def shifted_waveform(
    severity: str,
    phase: float,
    nominal: float,
    tau: Array,
    fraction: float,
) -> Array:
    """Move the event and keep the carrier phase at labelled time zero."""
    delta = fraction / FS
    return waveform(severity, phase + 2 * np.pi * nominal * delta, nominal, tau - delta)


def shifted_reference(severity: str, nominal: float, fraction: float) -> Array:
    """Regular phase derivative on the labelled grid."""
    slope = 0 if severity == "tone" else 2
    return np.asarray(nominal - slope * np.maximum(labels() - fraction / FS, 0))


def burst_mask(loss_prob: float, mean_samples: float, identity: list[int]) -> Mask:
    """Return True where a sample is delivered. Losses follow a stationary chain."""
    leave = 1 / mean_samples
    enter = loss_prob * leave / (1 - loss_prob)
    if not (0 < loss_prob < 1 and leave <= 1 and enter <= 1):
        raise ValueError("Invalid burst parameters")
    u = np.random.default_rng([*identity, BURST_STREAM]).random(N)
    lost = np.zeros(N, dtype=bool)
    lost[0] = u[0] < loss_prob
    for k in range(1, N):
        lost[k] = u[k] >= leave if lost[k - 1] else u[k] < enter
    return ~lost


@dataclass(frozen=True, eq=False)
class Applied:
    """Delivered voltage and what the chain did to it."""

    voltage: Array
    delivered: Array
    observed: Mask
    analog: Array
    offset_s: Array
    side_changes: int


def acquire(
    severity: str,
    phase: float,
    nominal: float,
    noise: Array,
    spec: Condition,
    fraction: float,
    identity: list[int],
) -> Applied:
    """Apply the v1 chain with a shifted event and optional loss bursts."""
    chain = spec.chain
    offset = clock_offset(chain, identity)
    t = labels()
    analog = shifted_waveform(severity, phase, nominal, t + offset, fraction) + noise
    v = analog
    if chain.clip_pu is not None:
        v = np.clip(v, -chain.clip_pu, chain.clip_pu)
    if chain.adc_bits is not None:
        v = quantize(v, chain.adc_bits, chain.adc_range_pu)
    if spec.burst_mean_samples is None:
        observed = observed_mask(chain, identity)
    else:
        observed = burst_mask(chain.loss_prob, spec.burst_mean_samples, identity)
    delivered = np.where(observed, v, np.nan)
    delta = fraction / FS
    return Applied(
        repair(delivered, chain.repair, chain.linear_delay_samples),
        delivered,
        observed,
        analog,
        offset,
        int(np.sum((t + offset >= delta) != (t >= delta))),
    )


def signals(p: Row) -> Iterator[Key]:
    """Matched signals in the order of the stored arrays. Clean noise has SNR inf."""
    for level in p["noise"]:
        snr = np.inf if level["snr_db"] is None else float(level["snr_db"])
        for nominal in p["nominal_hz"]:
            for severity in p["severities"]:
                positions = ["grid"] if severity == "tone" else p["event_positions"]
                for position in positions:
                    yield position, nominal, severity, level["kind"], snr


def noise_of(kind: str, snr: float, identity: list[int]) -> Array:
    # The clean kind returns zeros whatever the level.
    level = 40.0 if kind == "clean" else snr
    return np.asarray(noise_record(kind, N, identity, snr_db=level)[0])


def trial(p: Row, seed: int, block: int) -> tuple[Array, Array]:
    """Scores by signal, condition, method, window. Diagnostics by record."""
    identity = [seed, block]
    phase = phase_draw(identity)
    specs = [condition(p, name) for name in p["conditions"]]
    scores, applied = [], []
    for position, nominal, severity, kind, snr in signals(p):
        noise = noise_of(kind, snr, identity)
        fraction = event_fraction(position, identity)
        ref = shifted_reference(severity, nominal, fraction)
        args = (severity, phase, nominal, noise)
        base = acquire(*args, condition(p, "baseline"), fraction, identity)
        y0 = estimates(base.voltage, nominal)
        for spec in specs:
            r = acquire(*args, spec, fraction, identity)
            y = estimates(r.voltage, nominal)
            limit = np.inf if spec.chain.clip_pu is None else spec.chain.clip_pu
            change = (r.delivered - base.delivered)[r.observed]
            applied.append(
                (
                    r.side_changes,
                    1 - r.observed.mean(),
                    np.mean(np.abs(r.analog) > limit),
                    np.sqrt(np.mean(change**2)),
                ),
            )
            for m in METHODS:
                for span in WINDOWS.values():
                    row = score(y[m], y0[m], ref, span, p["min_support"])
                    scores.append([row[k] for k in SCORES])
    return np.array(scores, dtype=float), np.array(applied, dtype=float)


def weights(seed: int, reps: int, blocks: int) -> Array:
    """Block weights of a bootstrap that resamples whole blocks."""
    draws = np.random.default_rng(seed).integers(0, blocks, (reps, blocks))
    return np.stack([np.bincount(d, minlength=blocks) for d in draws]) / blocks


def summarize(keys: pd.DataFrame, scores: Array, p: Row) -> pd.DataFrame:
    """One row per cell and window. ``scores`` is block, cell, score."""
    x = {name: scores[:, :, i].T for i, name in enumerate(SCORES)}
    blocks = scores.shape[0]
    w = weights(p["bootstrap_seed"], p["bootstrap_reps"], blocks)
    out = keys.copy()
    out["planned"] = blocks
    out["eligible"] = x["eligible"].sum(axis=1).astype(int)
    out["availability"] = x["available"].sum(axis=1) / x["expected"].sum(axis=1)
    for name in ("rmse", "rmse_baseline"):
        out[name] = x[name].mean(axis=1)
        out[f"{name}_median"] = np.median(x[name], axis=1)
        out[f"{name}_max"] = x[name].max(axis=1)
    for name in ("rmse_change", "bias_change", "change_rms"):
        out[name] = x[name].mean(axis=1)
        parts = np.array_split(x[name], max(1, len(x[name]) // 1000))
        bounds = [np.percentile(a @ w.T, [2.5, 97.5], axis=1) for a in parts]
        out[f"{name}_lo"], out[f"{name}_hi"] = np.concatenate(bounds, axis=1)
    out["change_rms_median"] = np.median(x["change_rms"], axis=1)
    out["change_rms_max"] = x["change_rms"].max(axis=1)
    out["change_rms_max_block"] = x["change_rms"].argmax(axis=1)
    return out


def arm(blocks: pd.DataFrame, method: str, side: Row) -> pd.DataFrame:
    """Rows of one registered numerator or denominator, ordered by block."""
    keep = (
        (blocks.severity == "composite")
        & (blocks.nominal_hz == 60)
        & (blocks.noise == "gaussian")
        & (blocks.snr_db == side.get("snr_db", 40))
        & (blocks.position == side["position"])
        & (blocks.condition == side["condition"])
        & (blocks.method == method)
    )
    return blocks[keep].sort_values("block")


def verdict(lo: float, hi: float, region: list[float | None]) -> str:
    low = -np.inf if region[0] is None else region[0]
    high = np.inf if region[1] is None else region[1]
    if not np.isfinite([lo, hi]).all():
        return "NOT EVALUABLE"
    if low <= lo and hi <= high:
        return "SUPPORTED"
    return "REFUTED" if hi < low or lo > high else "INCONCLUSIVE"


def headline(blocks: pd.DataFrame, p: Row) -> pd.DataFrame:
    """Registered ratios. All hypotheses share the same block resamples."""
    table = p["headline"]["hypotheses"]
    count = blocks.block.nunique()
    w = weights(p["headline_seed"], p["headline_reps"], count)
    tail = 100 * 0.05 / len(table) / 2
    rows = []
    for name, h in table.items():
        found = {
            s: arm(blocks, h["method"], h[s]) for s in ("numerator", "denominator")
        }
        a, b = (f.change_rms.to_numpy() for f in found.values())
        if not len(a) == len(b) == count:
            raise ValueError("Incomplete paired blocks")
        lo, hi = np.percentile((w @ a) / (w @ b), [tail, 100 - tail])
        row: Row = dict(hypothesis=name, method=h["method"], ratio=a.mean() / b.mean())
        row |= dict(lo=lo, hi=hi, region_lo=h["region"][0], region_hi=h["region"][1])
        row["verdict"] = verdict(lo, hi, h["region"])
        for side, x in (("numerator", a), ("denominator", b)):
            row |= {
                f"{side}_mean": x.mean(),
                f"{side}_median": np.median(x),
                f"{side}_max": x.max(),
                f"{side}_max_block": int(x.argmax()),
            }
        rows.append(row)
    return pd.DataFrame(rows)


def detections(v: Array) -> Array:
    """Samples where the crossing detector emits. The first one is not visible."""
    emitted = crossing(np.arange(N) / FS, v)[2]
    seen = np.isfinite(emitted)
    new = seen & (np.r_[np.nan, emitted[:-1]] != emitted)
    return np.flatnonzero(new)


def crossing_rmse(v: Array, reference: Array) -> float:
    pair = rising(v)
    return float(score(pair, pair, reference, WINDOWS["primary"], 0.95)["rmse"])


def outlier_tests(
    severity: str,
    nominal: int,
    kind: str,
    snr: float,
    fraction: float,
    identity: list[int],
    limit: float,
) -> Row:
    """Registered interventions on the noise of one crossing baseline outlier."""
    phase = phase_draw(identity)
    noise = noise_of(kind, snr, identity)
    clean = shifted_waveform(severity, phase, nominal, labels(), fraction)
    reference = shifted_reference(severity, nominal, fraction)
    near = 2 * FS // 1000
    expected, found = detections(clean), detections(clean + noise)
    extra = np.array(
        [k for k in found if not np.any(np.abs(expected - k) <= near)],
        dtype=int,
    )
    local = np.zeros(N, dtype=bool)
    for k in extra:
        local[max(k - near, 0) : k + near + 1] = True
    half = round(FS / nominal / 2)
    elsewhere = np.r_[np.zeros(half, dtype=bool), local[:-half]]
    tone = shifted_waveform("tone", phase, nominal, labels(), 0.0)
    row: Row = dict(
        extra_crossings=len(extra),
        first_extra_ms=float((extra[0] - EVENT) / 10) if len(extra) else np.nan,
        limit_hz=limit,
        rmse_hz=crossing_rmse(clean + noise, reference),
        rmse_noise_free_hz=crossing_rmse(clean, reference),
        rmse_local_hz=crossing_rmse(clean + np.where(local, 0, noise), reference),
        rmse_elsewhere_hz=crossing_rmse(
            clean + np.where(elsewhere, 0, noise),
            reference,
        ),
        rmse_no_event_hz=crossing_rmse(tone + noise, np.full(N, float(nominal))),
    )
    attributed = row["rmse_local_hz"] <= limit < row["rmse_elsewhere_hz"]
    return row | dict(verdict="ATTRIBUTED" if attributed else "UNKNOWN")


def find_outliers(
    keys: pd.DataFrame,
    scores: Array,
    p: Row,
    seed: int,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """List baseline outliers, test their cause and show their weight in the means."""
    ratio = p["outliers"]["ratio"]
    base = scores[:, :, SCORES.index("rmse_baseline")]
    change = scores[:, :, SCORES.index("change_rms")]
    keep = (keys.window == "primary") & (keys.condition == "baseline")
    rows, effects = [], []
    for i in np.flatnonzero(keep):
        x = base[:, i]
        flagged = np.flatnonzero(x > ratio * np.median(x))
        if not flagged.size:
            continue
        cell = {k: keys.iloc[i][k] for k in [*SIGNAL, "method"]}
        for block in flagged:
            row = cell | dict(block=int(block), rmse_baseline=x[block])
            row |= dict(cell_median=np.median(x), verdict="UNKNOWN")
            if cell["method"] == "crossing":
                identity = [seed, int(block)]
                row |= outlier_tests(
                    cell["severity"],
                    int(cell["nominal_hz"]),
                    cell["noise"],
                    cell["snr_db"],
                    event_fraction(cell["position"], identity),
                    identity,
                    ratio * float(np.median(x)),
                )
            rows.append(row)
        same = (keys.window == "primary") & (keys.condition != "baseline")
        for name, value in cell.items():
            same &= keys[name] == value
        for j in np.flatnonzero(same):
            y = change[:, j]
            effects.append(
                cell
                | dict(
                    condition=keys.condition[j],
                    outlier_blocks=" ".join(map(str, flagged)),
                    mean=y.mean(),
                    median=np.median(y),
                    max=y.max(),
                    mean_without=np.delete(y, flagged).mean(),
                ),
            )
    return pd.DataFrame(rows), pd.DataFrame(effects)


def grid_comparison(primary: pd.DataFrame) -> pd.DataFrame:
    """Registered v1, post-hoc v1 and v2 side by side, in Hz.

    The v1 median and maximum come from the post-hoc v1 supplement. No median or
    maximum was published for the relocated event sample.
    """
    index = ["nominal_hz", "severity", "noise", "condition", "method"]
    frozen = pd.read_csv(V1 / "primary.csv").set_index(index)
    spread = pd.read_csv(V1_SUPPLEMENT / "spread.csv").set_index(index)
    kept = pd.read_csv(V1_SUPPLEMENT / "event_sample.csv").set_index(index)
    keep = (primary.snr_db == 40) | (primary.noise == "clean")
    ours = primary[keep].set_index(["position", *index]).sort_index()
    rows = []
    for noise in ("clean", "gaussian"):
        for f in (50, 60):
            for method in METHODS:
                for name in CLOCK:
                    key = (f, "composite", noise, name, method)
                    row = dict(zip(index, key, strict=True)) | dict(
                        v1_grid_mean=frozen.change_rms[key],
                        v1_grid_median=spread.change_rms_median[key],
                        v1_grid_max=spread.change_rms_max[key],
                        v1_relocated_mean=kept.change_rms_kept[key],
                    )
                    for position in ("grid", "mid", "random"):
                        cell = ours.loc[(position, *key)]
                        row |= {
                            f"v2_{position}_mean": cell.change_rms,
                            f"v2_{position}_median": cell.change_rms_median,
                            f"v2_{position}_max": cell.change_rms_max,
                        }
                    rows.append(row)
    return pd.DataFrame(rows)


def ratio_text(x: float) -> str:
    return f"{x:.3f}".replace(".", ",") if x < 2 else f"{x:.2f}".replace(".", ",")


def triple(row: pd.Series, prefix: str) -> str:
    """Mean, median and maximum in mHz."""
    return " / ".join(spanish(row[f"{prefix}_{k}"]) for k in ("mean", "median", "max"))


def headline_markdown(table: pd.DataFrame) -> str:
    words = {
        "SUPPORTED": "Se sostiene",
        "REFUTED": "Refutada",
        "INCONCLUSIVE": "No concluyente",
        "NOT EVALUABLE": "No evaluable",
    }
    lines = [
        "| | Método | Cociente | Intervalo | Región registrada | Numerador, mHz "
        "| Denominador, mHz | Resultado |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for _, r in table.iterrows():
        top = np.isfinite(r.region_hi)
        low, high = (f"{x:g}".replace(".", ",") for x in (r.region_lo, r.region_hi))
        region = f"{low} a {high}" if top else f"más de {low}"
        lines.append(
            f"| {r.hypothesis} | {SHORT[r.method]} | {ratio_text(r.ratio)} "
            f"| {ratio_text(r.lo)} a {ratio_text(r.hi)} | {region} "
            f"| {triple(r, 'numerator')} | {triple(r, 'denominator')} "
            f"| {words[r.verdict]} |",
        )
    return "\n".join(lines)


def comparison_markdown(table: pd.DataFrame) -> str:
    """Composite with Gaussian noise at 40 dB, both nominals."""
    lines = [
        "| Condición | Método | v1 rejilla | v1 recolocada | v2 rejilla | v2 mitad "
        "| v2 aleatoria |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    part = table[table.noise == "gaussian"]
    for name in CLOCK:
        for method in METHODS:
            for _, r in part[
                (part.condition == name) & (part.method == method)
            ].iterrows():
                cells = [
                    triple(r, "v1_grid"),
                    spanish(r.v1_relocated_mean),
                    *(triple(r, f"v2_{k}") for k in ("grid", "mid", "random")),
                ]
                lines.append(
                    f"| {TABLE_ROWS[name]} | {SHORT[method]} {r.nominal_hz} | "
                    + " | ".join(cells)
                    + " |",
                )
    return "\n".join(lines)


def key_table(p: Row) -> pd.DataFrame:
    names = [*CELL, "window"]
    rows = [
        (*s, c, m, w)
        for s in signals(p)
        for c in p["conditions"]
        for m in METHODS
        for w in WINDOWS
    ]
    return pd.DataFrame(rows, columns=names)


def stored_blocks(keys: pd.DataFrame, scores: Array) -> pd.DataFrame:
    """Block values behind the headline and the grid comparison."""
    keep = (
        (keys.window == "primary")
        & (keys.severity == "composite")
        & keys.noise.isin(["clean", "gaussian"])
        & keys.condition.isin(STORED)
    )
    parts = []
    for block, x in enumerate(scores):
        part = keys[keep][CELL].copy()
        part.insert(0, "block", block)
        for name in ("rmse_baseline", "change_rms"):
            part[name] = x[keep.to_numpy(), SCORES.index(name)]
        parts.append(part)
    return pd.concat(parts, ignore_index=True)


def chain_checks(
    summary: pd.DataFrame,
    applied: pd.DataFrame,
    p: Row,
) -> pd.DataFrame:
    """Closed forms of v1 on the clean on-grid records, for the v1 conditions."""
    plain = {k: v for k, v in p["conditions"].items() if "burst_mean_samples" not in v}
    q = p | dict(conditions=plain, analytic_tolerance=0.05)
    grid = summary[summary.position == "grid"]
    return pd.DataFrame(analytic_checks(grid, applied, q))


def map_blocks(p: Row, seed: int, blocks: int, workers: int) -> tuple[Array, Array]:
    task = partial(trial, p, seed)
    if workers == 1:
        parts = [task(b) for b in range(blocks)]
    else:
        with ProcessPoolExecutor(workers) as pool:
            parts = list(pool.map(task, range(blocks)))
    return np.stack([a for a, _ in parts]), np.stack([b for _, b in parts])


def write_csv(frame: pd.DataFrame, path: Path, digits: int = 6) -> None:
    gz = {"method": "gzip", "mtime": 0} if path.suffix == ".gz" else None
    frame.to_csv(
        path,
        index=False,
        float_format=f"%.{digits}g",
        lineterminator="\n",
        compression=gz,
    )


def run(split: str, output: Path, workers: int = 1, blocks: int | None = None) -> Row:
    """Write a new folder. Fewer blocks than registered are labelled reduced."""
    p = load_protocol()
    seed = p[f"{split}_seed"]
    planned = p["blocks"] if blocks is None else blocks
    if not 1 <= planned <= p["blocks"]:
        raise ValueError("Blocks outside the registered range")
    started = time.perf_counter()
    scores, applied = map_blocks(p, seed, planned, workers)
    keys = key_table(p)
    summary = summarize(keys, scores, p)
    primary = summary[summary.window == "primary"].drop(columns="window")
    records = keys[(keys.window == "primary") & (keys.method == METHODS[0])]
    records = records[[*SIGNAL, "condition"]].reset_index(drop=True)
    diagnostics = pd.concat(
        [records.join(pd.DataFrame(a, columns=APPLIED)) for a in applied],
        ignore_index=True,
    )
    chain = diagnostics.groupby([*SIGNAL, "condition"], sort=False)
    applied_table = chain[list(APPLIED)].mean().reset_index()
    applied_table["side_changes_total"] = chain.side_changes.sum().to_numpy()
    applied_table["blocks_without_loss"] = chain.lost_fraction.apply(
        lambda x: int((x == 0).sum()),
    ).to_numpy()
    checks = chain_checks(summary, diagnostics, p)
    blocks_table = stored_blocks(keys, scores)
    outliers, effects = find_outliers(keys, scores, p, seed)
    result = dict(
        id=p["version"],
        protocol_sha256=PROTOCOL_SHA256,
        split=split,
        blocks=planned,
        reduced=planned != p["blocks"],
        records=len(diagnostics),
        checks=len(checks),
        checks_passed=bool(checks.passed.all()),
        withheld_cells=int((primary.eligible < planned).sum()),
    )
    with new_directory(output) as stage:
        write_csv(summary, stage / "summary.csv.gz")
        write_csv(primary, stage / "primary.csv.gz")
        write_csv(blocks_table, stage / "blocks.csv.gz", 10)
        for name, frame in (
            ("headline", headline(blocks_table, p)),
            ("grid_comparison", grid_comparison(primary)),
            ("applied", applied_table),
            ("analytic", checks),
            ("outliers", outliers),
            ("outlier_effects", effects),
        ):
            write_csv(frame, stage / f"{name}.csv")
        write_json(stage / "result.json", result)
        write_json(
            stage / "manifest.json",
            {f.name: file_hash(f) for f in sorted(stage.iterdir())},
        )
    return result | dict(seconds=round(time.perf_counter() - started, 1))


def same(found: pd.DataFrame, stored: pd.DataFrame, name: str) -> None:
    """Compare two tables within the precision of the stored text."""
    try:
        pd.testing.assert_frame_equal(
            found.reset_index(drop=True),
            stored.reset_index(drop=True),
            rtol=1e-5,
            check_dtype=False,
        )
    except AssertionError as error:
        raise ValueError(f"{name} is not reproduced: {error}") from error


def check_files(folder: Path) -> None:
    """Require exactly the registered files, with the hashes of the single run."""
    path = folder / "manifest.json"
    if {f.name for f in folder.iterdir()} != {*COMMITTED, path.name}:
        raise ValueError("Evidence files are missing or unexpected")
    manifest = json.loads(path.read_text(encoding="utf8"))
    if set(manifest) != {*COMMITTED, UNCOMMITTED}:
        raise ValueError("The manifest lists other files")
    if file_hash(path) != MANIFEST_SHA256:
        raise ValueError("The manifest changed")
    for name in COMMITTED:
        if file_hash(folder / name) != manifest[name]:
            raise ValueError(f"{name} differs from the manifest")


def check_tables(folder: Path, p: Row) -> None:
    """Rebuild every number that follows from the stored block values."""
    blocks = pd.read_csv(folder / "blocks.csv.gz")
    primary = pd.read_csv(folder / "primary.csv.gz")
    for name, found in (
        ("headline", headline(blocks, p)),
        ("grid_comparison", grid_comparison(primary)),
    ):
        same(found, pd.read_csv(folder / f"{name}.csv"), name)
    groups = blocks.groupby(CELL, sort=False)
    index = pd.MultiIndex.from_frame(primary[CELL])
    for column in ("change_rms", "rmse_baseline"):
        found = groups[column].agg(["mean", "median", "max"])
        stored = primary.set_index(index).loc[found.index]
        for name, suffix in (("mean", ""), ("median", "_median"), ("max", "_max")):
            same(
                found[[name]],
                stored[[column + suffix]].set_axis([name], axis=1),
                f"primary {column}{suffix}",
            )
    effects = pd.read_csv(folder / "outlier_effects.csv")
    stored = primary.set_index(index).loc[pd.MultiIndex.from_frame(effects[CELL])]
    stored = stored[["change_rms", "change_rms_median", "change_rms_max"]]
    names = ["mean", "median", "max"]
    same(effects[names], stored.set_axis(names, axis=1), "outlier_effects")


def check_applied(folder: Path, p: Row) -> None:
    """Recompute side changes and losses of every record. They need no estimator."""
    stored = pd.read_csv(folder / "applied.csv")
    t = labels()
    rows = {}
    identities = [[p["confirmation_seed"], b] for b in range(p["blocks"])]
    for name in p["conditions"]:
        spec = condition(p, name)
        offsets = [clock_offset(spec.chain, i) for i in identities]
        if spec.burst_mean_samples is None:
            masks = [observed_mask(spec.chain, i) for i in identities]
        else:
            args = (spec.chain.loss_prob, spec.burst_mean_samples)
            masks = [burst_mask(*args, i) for i in identities]
        lost = np.array([1 - m.mean() for m in masks])
        for position in p["event_positions"]:
            events = [event_fraction(position, i) / FS for i in identities]
            sides = [
                np.sum((t + o >= e) != (t >= e))
                for o, e in zip(offsets, events, strict=True)
            ]
            rows[position, name] = dict(
                side_changes=np.mean(sides),
                lost_fraction=lost.mean(),
                side_changes_total=np.sum(sides),
                blocks_without_loss=np.sum(lost == 0),
            )
    expected = [(*s, c) for s in signals(p) for c in p["conditions"]]
    keys = pd.DataFrame(expected, columns=[*SIGNAL, "condition"])
    same(keys, stored[[*SIGNAL, "condition"]], "applied keys")
    found = pd.DataFrame(
        [rows[r.position, r.condition] for r in keys.itertuples()],
    )
    same(found, stored[list(found)], "applied")


def check_outliers(folder: Path, p: Row, rows: int | None = None) -> None:
    """Repeat the interventions of the first ``rows`` outliers, or of all."""
    stored = pd.read_csv(folder / "outliers.csv")
    primary = pd.read_csv(folder / "primary.csv.gz")
    ratio = p["outliers"]["ratio"]
    base = primary[primary.condition == "baseline"]
    keys = [*SIGNAL, "method"]
    flagged = base[base.rmse_baseline_max > ratio * base.rmse_baseline_median]
    listed = set(stored[keys].itertuples(index=False, name=None))
    if listed != set(flagged[keys].itertuples(index=False, name=None)):
        raise ValueError("The outlier table omits or adds a cell")
    worst = stored.groupby(keys).rmse_baseline.max()
    top = base.set_index(keys).rmse_baseline_max.loc[worst.index]
    np.testing.assert_allclose(worst, top, rtol=1e-5)
    medians = base.set_index(keys).rmse_baseline_median
    found = []
    for r in stored.head(rows).itertuples():
        if r.method != "crossing":
            raise ValueError("The outlier table has another method")
        identity = [p["confirmation_seed"], int(r.block)]
        median = float(medians[tuple(getattr(r, k) for k in keys)])
        tests = outlier_tests(
            r.severity,
            int(r.nominal_hz),
            r.noise,
            r.snr_db,
            event_fraction(r.position, identity),
            identity,
            ratio * median,
        )
        cell = {k: getattr(r, k) for k in keys} | dict(block=r.block)
        cell |= dict(rmse_baseline=tests["rmse_hz"], cell_median=median)
        found.append(cell | tests)
    same(pd.DataFrame(found)[list(stored)], stored.head(rows), "outliers")


def check_rerun(folder: Path, p: Row, count: int) -> None:
    """Simulate the first blocks again and compare all that the tables keep."""
    keys = key_table(p)
    scores, _ = map_blocks(p, p["confirmation_seed"], count, 1)
    blocks = pd.read_csv(folder / "blocks.csv.gz")
    same(stored_blocks(keys, scores), blocks[blocks.block < count], "blocks")
    keep = (keys.window == "primary").to_numpy()
    primary = pd.read_csv(folder / "primary.csv.gz")
    same(keys[keep][CELL], primary[CELL], "primary keys")
    # A cell of 60 blocks bounds each of its blocks and equals its worst one.
    for column in ("change_rms", "rmse_baseline"):
        x = scores[:, keep, SCORES.index(column)]
        if np.any(x > primary[f"{column}_max"].to_numpy() * (1 + 1e-5) + 1e-12):
            raise ValueError(f"primary {column}_max is below a repeated block")
    x = scores[:, keep, SCORES.index("change_rms")]
    cells = np.flatnonzero(primary.change_rms_max_block < count)
    worst = x[primary.change_rms_max_block.to_numpy()[cells], cells]
    np.testing.assert_allclose(
        worst,
        primary.change_rms_max.to_numpy()[cells],
        rtol=1e-5,
        atol=1e-9,
    )
    base = scores[:, keep, SCORES.index("rmse_baseline")]
    limit = p["outliers"]["ratio"] * primary.rmse_baseline_median.to_numpy()
    baseline = (primary.condition == "baseline").to_numpy()
    b, i = np.nonzero((base > limit) & baseline)
    names = [*SIGNAL, "method"]
    found = {(int(k), *primary[names].iloc[j]) for k, j in zip(b, i, strict=True)}
    listed = pd.read_csv(folder / "outliers.csv")
    listed = listed[listed.block < count][["block", *names]]
    if found != set(listed.itertuples(index=False, name=None)):
        raise ValueError("The outlier table differs from a repeated block")


def check(folder: Path = EVIDENCE, rerun: int = 1) -> Row:
    """Verify the committed evidence and repeat the first ``rerun`` blocks."""
    p = load_protocol()
    check_files(folder)
    result = json.loads((folder / "result.json").read_text(encoding="utf8"))
    if (result["split"], result["blocks"]) != ("confirmation", p["blocks"]):
        raise ValueError("The evidence is not the registered confirmation")
    check_tables(folder, p)
    check_applied(folder, p)
    check_outliers(folder, p)
    if rerun:
        check_rerun(folder, p, rerun)
    return dict(checked=len(COMMITTED), rerun_blocks=rerun, protocol=p["version"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify the evidence")
    parser.add_argument("--rerun", type=int, default=1, help="blocks --check repeats")
    parser.add_argument("--split", choices=("calibration", "confirmation"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--blocks", type=int, help="reduced run, not the study")
    args = parser.parse_args()
    if args.check:
        print(json.dumps(check(rerun=args.rerun)))
        return
    if args.split is None or args.output is None:
        parser.error("--split and --output are required without --check")
    result = run(args.split, args.output, args.workers, args.blocks)
    print(json.dumps(result))
    if not result["checks_passed"] and not result["reduced"]:
        raise SystemExit("Analytic checks failed")


if __name__ == "__main__":
    main()
