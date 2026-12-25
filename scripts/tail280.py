"""Paired tail errors of the frozen P03 controls and versioned methods (#280).

Protocol: docs/next/protocols/tail280.json, pushed before this file.

``run`` generates the 60 new blocks, scores 25 methods and writes one table per
unit. ``reduce`` builds every published table from those files. ``--check``
repeats the reduction and, with ``--p03``, the first two blocks.

No output is clipped, dropped or shifted. A missing sample ranks as the worst
error in a quantile. The 0 to 120 Hz flag is a counter.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
import csv
from dataclasses import dataclass
import gzip
import hashlib
import io
from itertools import combinations, pairwise
import json
import math
from pathlib import Path
import platform
import time
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scripts.excursions280 import EVIDENCE, ROOT, Row, close, outside, text

from openfreqbench.adapters.freshness import collect_stream, zero_crossing_declaration
from openfreqbench.application import panel_signals as frozen
from openfreqbench.application.panel_protocol import MODULES
from openfreqbench.estimators.monophasic.f3_recursive.rls import RLSEstimator
from openfreqbench.estimators.monophasic.f3_recursive.zero_crossing import (
    ZeroCrossingEstimator,
)
from openfreqbench.estimators.monophasic.f6_time_frequency.tkeo_backward import (
    TKEOBackwardV1,
)
from openfreqbench.experimental import ExperimentalRegistry
from openfreqbench.metrics import freshness

Floats = NDArray[np.float64]
Bools = NDArray[np.bool_]
PROTOCOL = ROOT / "docs/next/protocols/tail280.json"
SPEC: dict[str, Any] = json.loads(PROTOCOL.read_text(encoding="utf-8"))
SEED, BLOCKS = SPEC["data"]["seed"], SPEC["data"]["blocks"]
STRATA = tuple(SPEC["strata"])
VERSIONED = SPEC["methods"]["versioned"]
PAIRS = [(c, v) for c, vs in SPEC["methods"]["pairs"].items() for v in vs]
MAIN = (("rls", "RLS.measured-joseph"), ("zcd", "ZeroCrossing.measured-v1"))
NATURAL = (("zcd", "ZeroCrossing.fresh-v1"), ("ipdft", "IpDFT.hann-in-band"))
FS, FIRST, LAST = frozen.FS, frozen.EVENT + 1, 8001
MS = 1000 / FS
IMPOSED = 200
WIDTH, STRIDE = 1000, 100
RANK_SEED, RESAMPLES = 2802026, 2000
PER_BLOCK = ("blocks", "windows", "missing", "held", "inputs")


# ── Statistics ───────────────────────────────────────────────────────────────


def worst_quantile(error: Floats, available: Bools, q: float) -> float:
    """Order statistic ceil(q n) of the absolute error, missing as infinity."""
    values = np.sort(np.where(available, np.abs(error), np.inf))
    return float(values[math.ceil(q * len(values)) - 1])


def binomial_tail(wins: int, n: int) -> float:
    """P(X >= wins) for n fair coins."""
    return float(sum(math.comb(n, k) for k in range(wins, n + 1)) / 2**n)


def median_interval(values: Floats, confidence: float) -> tuple[float, float]:
    """Exact two-sided order-statistic interval of the median."""
    x = np.sort(values)
    n, k = len(x), 0
    while binomial_tail(n - k, n) <= (1 - confidence) / 2:  # P(X <= k)
        k += 1
    if not k:
        return -math.inf, math.inf
    return float(x[k - 1]), float(x[n - k])


def holm(p: list[float]) -> list[float]:
    """Return the Holm-adjusted p values in the original order."""
    order = sorted(range(len(p)), key=p.__getitem__)
    out, running = [0.0] * len(p), 0.0
    for position, i in enumerate(order):
        running = max(running, min(1.0, (len(p) - position) * p[i]))
        out[i] = running
    return out


def effective_size(values: Floats) -> dict[str, float]:
    """Compare correlated windows with independent ones. Rows are blocks.

    The variance of the overall mean comes from the block means only.
    """
    blocks, windows = values.shape
    means = values.mean(axis=1)
    variance = float(np.var(values, ddof=1))
    of_mean = float(np.var(means, ddof=1)) / blocks
    return dict(
        windows=blocks * windows,
        effective=variance / of_mean if of_mean else math.nan,
        naive_se=math.sqrt(variance / (blocks * windows)),
        block_se=math.sqrt(of_mean),
        mean=float(values.mean()),
    )


def rmse(error: Floats) -> float:
    return float(np.sqrt(np.mean(error**2))) if error.size else math.nan


def missing_contrasts(
    reference: Floats,
    control: Floats,
    has_control: Bools,
    versioned: Floats,
    has_versioned: Bools,
) -> dict[str, float]:
    """Score one pair on own, common and full support. Control minus versioned.

    The own-support difference compares different samples. It is reported to
    show what abstention does to it, never alone.
    """
    a, b = control - reference, versioned - reference
    both = has_control & has_versioned
    x, y = worst_quantile(a, has_control, 0.95), worst_quantile(b, has_versioned, 0.95)
    some = has_control.any() and has_versioned.any()
    return dict(
        control_available=int(has_control.sum()),
        versioned_available=int(has_versioned.sum()),
        common=int(both.sum()),
        own_rmse=rmse(a[has_control]) - rmse(b[has_versioned]),
        common_rmse=rmse(a[both]) - rmse(b[both]),
        # Added to the registered statistics: the same quantile without the
        # missing samples, so that a reversal is not a change of metric.
        own_q95=(
            worst_quantile(a[has_control], np.ones(int(has_control.sum()), bool), 0.95)
            - worst_quantile(
                b[has_versioned],
                np.ones(int(has_versioned.sum()), bool),
                0.95,
            )
            if some
            else math.nan
        ),
        # Two infinite tails are not comparable.
        worst_q95=math.nan if math.isinf(x) and math.isinf(y) else x - y,
    )


def signs_disagree(naive: float, other: float) -> bool:
    return bool(naive * other < 0)


# ── Methods ──────────────────────────────────────────────────────────────────


@dataclass
class Output:
    hz: Floats
    valid: Bools | None  # None without a validity channel
    failure: str = ""
    # Raw estimate at each internal update, before any limit or rejection.
    raw: Floats | None = None
    limited: Bools | None = None

    @property
    def available(self) -> Bools:
        finite = np.isfinite(self.hz)
        return finite if self.valid is None else finite & self.valid


def _stream(
    step: Callable[[float, float], tuple[Any, ...]],
    t: Floats,
    v: Floats,
) -> Output:
    """Deliver one sample at a time. An exception keeps what came before."""
    n = len(v)
    hz, raw = np.full(n, np.nan), np.full(n, np.nan)
    valid, limited = np.zeros(n, bool), np.zeros(n, bool)
    failure = ""
    for i, (x, s) in enumerate(zip(v.tolist(), t.tolist(), strict=True)):
        try:
            hz[i], valid[i], raw[i], limited[i] = step(x, s)
        except (ArithmeticError, ValueError) as error:
            failure = f"{type(error).__name__}@{i}"
            break
    return Output(hz, valid, failure, raw, limited)


def versioned(name: str, t: Floats, v: Floats) -> Output:
    """Run one versioned method and read the estimate behind each output."""
    spec = VERSIONED[name]
    if "class" in spec:
        tkeo = TKEOBackwardV1()

        def step_tkeo(x: float, _: float) -> tuple[Any, ...]:
            hz, valid, _code = tkeo.update(x)
            return hz, valid, math.nan, False

        return _stream(step_tkeo, t, v)
    identity = spec.get("registry") or spec["experimental"]
    model = ExperimentalRegistry.build(identity, dict(spec["config"]))

    def step(x: float, s: float) -> tuple[Any, ...]:
        raw, limited = math.nan, False
        if isinstance(model, RLSEstimator):
            before = model._theta
            o = model.update(x, s)
            if model._theta is not before:
                half = float(model._theta[0]) / 2
                if abs(half) <= 1:
                    raw = math.acos(half) / (2 * math.pi * model._dt_eff)
                limited = not (
                    model.MIN_VALID_FREQ_HZ <= raw <= model.MAX_VALID_FREQ_HZ
                )
        else:
            o = model.update(x, s)
            if isinstance(model, ZeroCrossingEstimator):
                raw = math.nan if model.candidate_hz is None else model.candidate_hz
                limited = model.decision == "rejected"
        return o.frequency_hz, o.valid, raw, limited

    return _stream(step, t, v)


def control(repo: Path, name: str, t: Floats, v: Floats) -> Output:
    from scripts.p03_plain import predict

    try:
        hz = predict(repo, name, t, v)
        if hz.shape != v.shape:
            raise ValueError("Unexpected output shape")
    except Exception as error:  # The label is kept and every sample is missing.
        return Output(np.full(len(v), np.nan), None, type(error).__name__)
    return Output(hz, None, "" if np.isfinite(hz).any() else "unavailable")


# ── One record ───────────────────────────────────────────────────────────────


def score(output: Output, reference: Floats) -> Row:
    """Score (0, 500] ms. Raw extremes include finite values declared invalid."""
    span = slice(FIRST, LAST)
    hz, ref, ok = output.hz[span], reference[span], output.available[span]
    finite = np.isfinite(hz)
    error = hz - ref
    kept = error[ok]
    planned = len(ref)
    over = int((np.abs(kept) > 0.5).sum())
    missing = planned - int(ok.sum())
    row: Row = dict(
        failure=output.failure,
        planned=planned,
        available=int(ok.sum()),
        nonfinite=int((~finite).sum()),
        finite_invalid=int((finite & ~ok).sum()),
        q95_hz=worst_quantile(error, ok, 0.95),
        q99_hz=worst_quantile(error, ok, 0.99),
        max_hz=float(np.abs(kept).max()) if kept.size else math.nan,
        rmse_hz=rmse(kept),
        bias_hz=float(kept.mean()) if kept.size else math.nan,
        signed_q01_hz=float(np.quantile(kept, 0.01)) if kept.size else math.nan,
        signed_q99_hz=float(np.quantile(kept, 0.99)) if kept.size else math.nan,
        delivered_min_hz=float(hz[finite].min()) if finite.any() else math.nan,
        delivered_max_hz=float(hz[finite].max()) if finite.any() else math.nan,
        missing_ms=missing * MS,
        over_half_hz_ms=over * MS,
        unusable_ms=(missing + over) * MS,
        outside_40_80_ms=int(((hz[ok] < 40) | (hz[ok] > 80)).sum()) * MS,
        flag_0_120_ms=int(outside(hz[ok]).sum()) * MS,
        longest_repeat=freshness.longest_repeated_run(hz),
    )
    if output.raw is not None and output.limited is not None:
        raw = output.raw[span]
        known = raw[np.isfinite(raw)]
        row["raw_min_hz"] = float(known.min()) if known.size else math.nan
        row["raw_max_hz"] = float(known.max()) if known.size else math.nan
        row["limited_updates"] = int(output.limited[span].sum())
    return row


def held(t: Floats, v: Floats, reference: Floats) -> Row:
    """Declared states of ZeroCrossing.measured-v1 on the scored window."""
    model = ZeroCrossingEstimator({"validity_policy": "measured-v1"})
    trace = collect_stream(model, v, t, lambda: zero_crossing_declaration(model)).trace
    span = slice(FIRST, LAST)
    error = (trace.frequency_hz - reference)[span]
    state, age = trace.state[span], freshness.ages(trace)[span] * 1000
    row: Row = {}
    for name in freshness.STATES:
        mask = state == name
        row[name] = int(mask.sum())
        row[f"{name}_rmse_hz"] = rmse(error[mask])
    known = age[np.isfinite(age)]
    row["age_median_ms"] = float(np.median(known)) if known.size else math.nan
    row["age_max_ms"] = float(known.max()) if known.size else math.nan
    return row


def block_tables(job: tuple[int, int, str]) -> dict[str, list[Row]]:
    """Run every stratum and method of one block."""
    seed, block, repo = job
    tables: dict[str, list[Row]] = {name: [] for name in PER_BLOCK}
    for stratum in STRATA:
        t, v, ref, _ = frozen.generate(stratum, block, seed)
        key = dict(stratum=stratum, block=block)
        digest = frozen.array_hash(v)
        if seed != frozen.SEED:
            old = frozen.array_hash(frozen.generate(stratum, block)[1])
            if old == digest:
                raise ValueError("The input repeats a 209-v1 record")
        tables["inputs"].append({**key, "input_sha256": digest})
        outputs = {m: control(Path(repo), m, t, v) for m in MODULES} if repo else {}
        outputs |= {m: versioned(m, t, v) for m in VERSIONED}
        for name, output in outputs.items():
            tables["blocks"].append({**key, "method": name, **score(output, ref)})
        tables["held"].append({**key, **held(t, v, ref)})
        if not repo:
            continue
        span = slice(FIRST, LAST)
        reference = ref[span]
        arms = {m: (o.hz[span], o.available[span]) for m, o in outputs.items()}
        early = np.arange(LAST - FIRST) < IMPOSED
        for old_name, new_name in NATURAL + MAIN:
            (a, has_a), (b, has_b) = arms[old_name], arms[new_name]
            pair = {**key, "control": old_name, "versioned": new_name}
            cases = {"natural": (has_a, has_b)}
            if (old_name, new_name) in MAIN:
                cases = {
                    "withheld from control": (has_a & ~early, has_b),
                    "withheld from versioned": (has_a, has_b & ~early),
                }
            for case, (x, y) in cases.items():
                tables["missing"].append(
                    {**pair, "case": case, **missing_contrasts(reference, a, x, b, y)},
                )
        for old_name, new_name in MAIN:
            (a, has_a), (b, has_b) = arms[old_name], arms[new_name]
            both = has_a & has_b
            for start in range(0, LAST - FIRST - WIDTH + 1, STRIDE):
                part = slice(start, start + WIDTH)
                full = both[part].all()
                tables["windows"].append(
                    dict(
                        **key,
                        control=old_name,
                        versioned=new_name,
                        start=start,
                        difference_hz=(
                            rmse((a - reference)[part]) - rmse((b - reference)[part])
                            if full
                            else math.nan
                        ),
                    ),
                )
    return tables


# ── Reduction ────────────────────────────────────────────────────────────────


def number(value: str) -> float:
    return float(value) if value else math.nan


class Blocks:
    """Per-block columns by stratum and method, always 60 values in order."""

    def __init__(self, rows: list[dict[str, str]], count: int) -> None:
        self.count = count
        self._rows = {(r["stratum"], r["method"], int(r["block"])): r for r in rows}
        if len(self._rows) != len(rows):
            raise ValueError("Duplicate record")

    def __call__(self, stratum: str, method: str, column: str) -> Floats:
        keys = [(stratum, method, b) for b in range(self.count)]
        return np.array([number(self._rows[k][column]) for k in keys])

    def failures(self, stratum: str, method: str) -> list[str]:
        rows = [self._rows[stratum, method, b] for b in range(self.count)]
        return [r["failure"] for r in rows if r["failure"]]


def difference(a: Floats, b: Floats) -> Floats:
    """a - b. Two infinite tails give NaN, which counts against a hypothesis."""
    both = np.isinf(a) & np.isinf(b)
    return np.where(both, np.nan, np.where(both, 0.0, a) - np.where(both, 0.0, b))


def primary(data: Blocks) -> list[Row]:
    rows: list[Row] = []
    for name, h in SPEC["primary"]["hypotheses"].items():
        old = data(h["stratum"], h["control"], "q99_hz")
        new = data(h["stratum"], h["versioned"], "q99_hz")
        d = difference(old, new)
        if h["difference"].startswith("versioned"):
            d = -d
        d = d + h["margin_hz"]
        undefined = int(np.isnan(d).sum())
        wins = int((d > 0).sum())
        low, high = (
            median_interval(d, 0.9875) if not undefined else (math.nan, math.nan)
        )
        rows.append(
            dict(
                role="primary",
                hypothesis=name,
                stratum=h["stratum"],
                control=h["control"],
                versioned=h["versioned"],
                difference=h["difference"],
                blocks=len(d),
                in_favour=wins,
                undefined=undefined,
                control_median_q99_hz=float(np.median(old)),
                versioned_median_q99_hz=float(np.median(new)),
                median_hz=float(np.median(d)),
                low_hz=low,
                high_hz=high,
                interval_family="simultaneous 95 % over H1-H4 (98.75 % each)",
                mean_hz=float(np.mean(d)),
                min_hz=float(np.min(d)),
                max_hz=float(np.max(d)),
                p_one_sided=binomial_tail(wins, len(d)),
            ),
        )
    for row, p in zip(rows, holm([r["p_one_sided"] for r in rows]), strict=True):
        row["p_holm"] = p
        contradicted = p > 0.05 and row["high_hz"] < 0
        row["verdict"] = (
            "supported"
            if p <= 0.05
            else "contradicted" if contradicted else "not supported"
        )
    return rows


def _pointwise(d: Floats) -> Row:
    if np.isnan(d).any():
        return dict(
            undefined=int(np.isnan(d).sum()),
            in_favour=int((d > 0).sum()),
            interval_family="withheld",
        )
    low, high = median_interval(d, 0.95)
    mean, median = float(np.mean(d)), float(np.median(d))
    return dict(
        undefined=0,
        in_favour=int((d > 0).sum()),
        median=median,
        low=low,
        high=high,
        interval_family="pointwise 95 %",
        mean=mean,
        min=float(d.min()),
        max=float(d.max()),
        mean_and_median_disagree=mean * median < 0,
    )


def contrasts(data: Blocks) -> list[Row]:
    columns = ("q95_hz", "q99_hz", "max_hz", "rmse_hz", "bias_hz", "unusable_ms")
    return [
        dict(
            role="exploratory",
            stratum=s,
            control=c,
            versioned=v,
            outcome=column,
            blocks=data.count,
            **_pointwise(difference(data(s, c, column), data(s, v, column))),
        )
        for s in STRATA
        for c, v in PAIRS
        for column in columns
    ]


def cells(data: Blocks) -> list[Row]:
    """Describe every method and stratum with its labels and extremes."""
    rows: list[Row] = []
    for s in STRATA:
        for m in (*MODULES, *VERSIONED):
            get = {
                k: data(s, m, k)
                for k in (
                    "available",
                    "nonfinite",
                    "finite_invalid",
                    "q95_hz",
                    "q99_hz",
                    "max_hz",
                    "rmse_hz",
                    "bias_hz",
                    "delivered_min_hz",
                    "delivered_max_hz",
                    "raw_min_hz",
                    "raw_max_hz",
                    "limited_updates",
                    "missing_ms",
                    "over_half_hz_ms",
                    "outside_40_80_ms",
                    "flag_0_120_ms",
                    "longest_repeat",
                )
            }
            labels = data.failures(s, m)
            planned = data(s, m, "planned").sum()
            row: Row = dict(
                role="exploratory",
                stratum=s,
                method=m,
                blocks=data.count,
                failures=len(labels),
                failure_labels=" ".join(sorted({x.split("@")[0] for x in labels})),
                availability=float(get["available"].sum() / planned),
                nonfinite=int(get["nonfinite"].sum()),
                finite_invalid=int(get["finite_invalid"].sum()),
                infinite_q99_blocks=int(np.isinf(get["q99_hz"]).sum()),
            )
            for k in ("q95_hz", "q99_hz", "max_hz", "rmse_hz"):
                x = get[k]
                row[f"{k}_median"] = float(np.median(x))
                row[f"{k}_mean"] = float(np.mean(x))
                row[f"{k}_worst"] = float(np.max(x))
            row["bias_hz_median"] = float(np.median(get["bias_hz"]))
            row["blocks_reading_high"] = int((get["bias_hz"] > 0).sum())
            # An empty record must not hide the extremes of the other blocks.
            for k, f in (
                ("delivered_min_hz", np.nanmin),
                ("delivered_max_hz", np.nanmax),
                ("raw_min_hz", np.nanmin),
                ("raw_max_hz", np.nanmax),
            ):
                known = np.isfinite(get[k]).any()
                row[k] = float(f(get[k])) if known else math.nan
            limited = get["limited_updates"]
            row["limited_updates"] = (
                "" if np.isnan(limited).all() else int(np.nansum(limited))
            )
            for k in (
                "missing_ms",
                "over_half_hz_ms",
                "outside_40_80_ms",
                "flag_0_120_ms",
            ):
                row[f"{k}_mean"] = float(np.mean(get[k]))
            row["flagged_blocks"] = int((get["flag_0_120_ms"] > 0).sum())
            row["longest_repeat_ms"] = float(get["longest_repeat"].max() * MS)
            row["freshness"] = "declared" if m == MAIN[1][1] else "unknown"
            rows.append(row)
    return rows


def ranks(values: Floats) -> Floats:
    """Average ranks along the last axis, 1 for the smallest."""
    x = np.atleast_2d(values)
    below = (x[:, None, :] < x[:, :, None]).sum(axis=2)
    equal = (x[:, None, :] == x[:, :, None]).sum(axis=2)
    return np.asarray(below + (equal + 1) / 2)


def kendall(a: Floats, b: Floats) -> float:
    """Kendall tau-b of two orders."""
    i, j = np.triu_indices(len(a), 1)
    x, y = np.sign(a[i] - a[j]), np.sign(b[i] - b[j])
    scale = math.sqrt(float((x != 0).sum()) * float((y != 0).sum()))
    return float((x * y).sum() / scale) if scale else math.nan


def rankings(data: Blocks) -> tuple[list[Row], list[Row]]:
    draw = np.random.default_rng(RANK_SEED).integers(
        0,
        data.count,
        (RESAMPLES, data.count),
    )
    rows: list[Row] = []
    orders: dict[str, Floats] = {}
    agreement: list[Row] = []
    for s in STRATA:
        q99 = np.stack([data(s, m, "q99_hz") for m in MODULES], axis=1)
        mean_rmse = np.stack([data(s, m, "rmse_hz") for m in MODULES], axis=1)
        # A record without output has no RMSE. It ranks last, not first.
        mean_rmse = np.where(np.isnan(mean_rmse), np.inf, mean_rmse)
        centre = np.median(q99, axis=0)
        rank = ranks(centre)[0]
        by_mean = ranks(mean_rmse.mean(axis=0))[0]
        spread = ranks(np.median(q99[draw], axis=1))
        low, high = np.quantile(spread, [0.025, 0.975], axis=0)
        orders[s] = centre
        order = np.argsort(rank, kind="stable")
        table = [
            dict(
                role="exploratory",
                stratum=s,
                method=MODULES[i],
                rank_q99=float(rank[i]),
                rank_low=float(low[i]),
                rank_high=float(high[i]),
                interval_family="pointwise 95 % rank interval",
                median_q99_hz=float(centre[i]),
                rank_mean_rmse=float(by_mean[i]),
                mean_rmse_hz=float(mean_rmse[:, i].mean()),
            )
            for i in order.tolist()
        ]
        for one, two in pairwise(table):
            one["separated_from_next"] = one["rank_high"] < two["rank_low"]
        rows.extend(table)
        agreement.append(
            dict(
                role="exploratory",
                comparison="q99 order against mean RMSE order",
                a=s,
                b=s,
                kendall_tau=kendall(centre, mean_rmse.mean(axis=0)),
                neighbours_not_separated=sum(
                    not r["separated_from_next"] for r in table[:-1]
                ),
            ),
        )
    agreement.extend(
        dict(
            role="exploratory",
            comparison="q99 order between strata",
            a=a,
            b=b,
            kendall_tau=kendall(orders[a], orders[b]),
        )
        for a, b in combinations(STRATA, 2)
    )
    return rows, agreement


def phase_split(data: Blocks) -> list[Row]:
    """Split the H4 difference by initial phase. Written after the result."""
    s, c, v = "F34", *MAIN[1]
    d = difference(data(s, v, "q99_hz"), data(s, c, "q99_hz"))
    phase = np.array([frozen.generate(s, b, SEED)[3] for b in range(data.count)])
    octant = np.floor((phase + np.pi) / (np.pi / 4)).astype(int)
    return [
        dict(
            role="post hoc",
            stratum=s,
            control=c,
            versioned=v,
            phase_from_deg=-180 + 45 * k,
            phase_to_deg=-135 + 45 * k,
            blocks=int((octant == k).sum()),
            versioned_higher=int((d[octant == k] > 0).sum()),
            median_hz=float(np.median(d[octant == k])),
            min_hz=float(d[octant == k].min()),
            max_hz=float(d[octant == k].max()),
        )
        for k in np.unique(octant).tolist()
    ]


def reversals(rows: list[dict[str, str]]) -> list[Row]:
    groups: dict[tuple[str, ...], list[dict[str, str]]] = {}
    for r in rows:
        key = (r["stratum"], r["control"], r["versioned"], r["case"])
        groups.setdefault(key, []).append(r)
    table: list[Row] = []
    for (s, c, v, case), group in groups.items():
        own, common, worst, same = (
            np.array([number(r[k]) for r in group])
            for k in ("own_rmse", "common_rmse", "worst_q95", "own_q95")
        )
        medians = [
            math.nan if np.isnan(x).any() else float(np.median(x))
            for x in (own, common, worst, same)
        ]
        table.append(
            dict(
                role="exploratory",
                stratum=s,
                control=c,
                versioned=v,
                case=case,
                blocks=len(group),
                control_available=sum(int(r["control_available"]) for r in group)
                / (len(group) * (LAST - FIRST)),
                versioned_available=sum(int(r["versioned_available"]) for r in group)
                / (len(group) * (LAST - FIRST)),
                naive_own_support_hz=medians[0],
                common_support_hz=medians[1],
                missing_as_worst_q95_hz=medians[2],
                naive_own_support_q95_hz=medians[3],
                undefined_blocks=int(np.isnan([own, common, worst]).any(axis=0).sum()),
                reversed_against_common=signs_disagree(medians[0], medians[1]),
                reversed_against_worst=signs_disagree(medians[0], medians[2]),
                q95_reversed_by_missing=signs_disagree(medians[3], medians[2]),
                blocks_reversed_against_common=int((own * common < 0).sum()),
            ),
        )
    return table


def overlap(rows: list[dict[str, str]], count: int) -> list[Row]:
    table: list[Row] = []
    for s in STRATA:
        for c, v in MAIN:
            x = np.array(
                [
                    number(r["difference_hz"])
                    for r in rows
                    if (r["stratum"], r["control"], r["versioned"]) == (s, c, v)
                ],
            ).reshape(count, -1)
            row: Row = dict(role="exploratory", stratum=s, control=c, versioned=v)
            incomplete = int(np.isnan(x).sum())
            row["incomplete_windows"] = incomplete
            if not incomplete:
                row.update(effective_size(x))
                row["disjoint_windows"] = count * (LAST - FIRST) // WIDTH
                row["se_ratio"] = row["block_se"] / row["naive_se"]
            table.append(row)
    return table


def held_summary(rows: list[dict[str, str]], count: int) -> list[Row]:
    table: list[Row] = []
    for s in STRATA:
        group = [r for r in rows if r["stratum"] == s]
        planned = count * (LAST - FIRST)
        row: Row = dict(role="exploratory", stratum=s, method=MAIN[1][1], blocks=count)
        for state in freshness.STATES:
            row[f"{state}_share"] = sum(int(r[state]) for r in group) / planned
        updates = np.array([int(r["updated"]) for r in group])
        row["updates_per_block_median"] = float(np.median(updates))
        for state in ("updated", "retained"):
            x = np.array([number(r[f"{state}_rmse_hz"]) for r in group])
            row[f"{state}_rmse_median_hz"] = float(np.median(x))
        row["age_median_ms"] = float(
            np.median([number(r["age_median_ms"]) for r in group]),
        )
        row["age_max_ms"] = max(number(r["age_max_ms"]) for r in group)
        table.append(row)
    return table


def reduce(tables: dict[str, list[dict[str, str]]], count: int) -> dict[str, str]:
    data = Blocks(tables["blocks"], count)
    order, agreement = rankings(data)
    return {
        "primary.csv": text(primary(data)),
        "contrasts.csv": text(contrasts(data)),
        "cells.csv": text(cells(data)),
        "rankings.csv": text(order),
        "ranking_agreement.csv": text(agreement),
        "missingness.csv": text(reversals(tables["missing"])),
        "overlap.csv": text(overlap(tables["windows"], count)),
        "held.csv": text(held_summary(tables["held"], count)),
        "phase_posthoc.csv": text(phase_split(data)),
    }


# ── Files ────────────────────────────────────────────────────────────────────


def packed(body: str) -> bytes:
    return gzip.compress(body.encode(), mtime=0)


def read(folder: Path) -> dict[str, list[dict[str, str]]]:
    return {
        name: list(
            csv.DictReader(
                io.StringIO(
                    gzip.decompress(
                        (folder / f"{name}.csv.gz").read_bytes(),
                    ).decode(),
                ),
            ),
        )
        for name in PER_BLOCK
    }


def simulate(
    seed: int,
    blocks: range,
    p03: Path | None,
    workers: int,
) -> dict[str, str]:
    jobs = [(seed, b, str(p03 or "")) for b in blocks]
    tables: dict[str, list[Row]] = {name: [] for name in PER_BLOCK}
    with ProcessPoolExecutor(min(workers, len(jobs))) as pool:
        for i, part in enumerate(pool.map(block_tables, jobs), 1):
            for name, rows in part.items():
                tables[name].extend(rows)
            if i % 10 == 0:
                print(f"{i}/{len(jobs)} blocks", flush=True)
    return {name: text(rows) for name, rows in tables.items()}


def controls_parity(p03: Path, campaign: Path) -> list[Row]:
    """Compare interpreted controls with stored 209-v1 traces, blocks 0 and 1."""
    rows: list[Row] = []
    for case in STRATA:
        for block in (0, 1):
            t, v, _, _ = frozen.generate(case, block)
            with np.load(campaign / "traces" / f"{case}-{block:02}.npz") as d:
                if str(d["input_sha256"]) != frozen.array_hash(v):
                    raise ValueError("The stored trace used another input")
                stored = d["predictions"]
            for i, name in enumerate(MODULES):
                hz = control(p03, name, t, v).hz
                same = np.isfinite(hz) == np.isfinite(stored[i])
                gap = np.abs(hz - stored[i])
                rows.append(
                    dict(
                        case=case,
                        block=block,
                        method=name,
                        same_mask=bool(same.all()),
                        largest_difference_hz=float(np.nanmax(gap)),
                    ),
                )
    return rows


def failure_audit(folder: Path, p03: Path) -> list[Row]:
    """Repeat every failed SVD outside the control. The labels do not change."""
    from scipy.linalg import svd as reference_svd

    original = np.linalg.svd

    def converges(function: Callable[[], Any]) -> bool:
        try:
            function()
        except np.linalg.LinAlgError:
            return False
        return True

    rows: list[Row] = []
    for r in read(folder)["blocks"]:
        if r["failure"] != "LinAlgError":
            continue
        t, v, _, _ = frozen.generate(r["stratum"], int(r["block"]), SEED)
        calls: list[Any] = []

        def recorded(
            a: Floats,
            *args: Any,
            calls: list[Any] = calls,
            **options: Any,
        ) -> Any:
            calls.append(np.array(a))
            return original(a, *args, **options)

        np.linalg.svd = recorded  # type: ignore[assignment]
        try:
            again = control(p03, r["method"], t, v)
        finally:
            np.linalg.svd = original
        a = calls[-1]
        rows.append(
            dict(
                role="post hoc",
                stratum=r["stratum"],
                block=int(r["block"]),
                method=r["method"],
                label=r["failure"],
                label_repeated=again.failure == r["failure"],
                svd_call=len(calls),
                rows=a.shape[0],
                columns=a.shape[1],
                finite=bool(np.isfinite(a).all()),
                numpy_same_matrix=converges(lambda a=a: original(a)),
                numpy_scaled_by_4e_15=converges(lambda a=a: original(a * (1 + 4e-15))),
                scipy_gesdd=converges(
                    lambda a=a: reference_svd(a, lapack_driver="gesdd"),
                ),
                scipy_gesvd=converges(
                    lambda a=a: reference_svd(a, lapack_driver="gesvd"),
                ),
                numpy=np.__version__,
            ),
        )
    return rows


def write_reduction(folder: Path, count: int) -> dict[str, str]:
    """Write the reduced tables and return the digest of each one."""
    tables = reduce(read(folder), count)
    for name, body in tables.items():
        (folder / name).write_text(body, encoding="utf-8", newline="\n")
    return {k: hashlib.sha256(v.encode()).hexdigest() for k, v in tables.items()}


def check(folder: Path, p03: Path | None, workers: int) -> bool:
    """Repeat the reduction and, if possible, the first two blocks."""
    stored = read(folder)
    ok = True
    for name, body in reduce(stored, BLOCKS).items():
        same = close(body, (folder / name).read_text(encoding="utf-8"), 1e-9, 1e-9)
        print(f"{name}: {'ok' if same else 'DIFFERENT'}")
        ok &= same
    fresh = simulate(SEED, range(2), p03, workers)
    names = PER_BLOCK if p03 else ("held",)
    for name in names:
        rows = [r for r in stored[name] if int(r["block"]) < 2]
        # The CSV columns come from the stored header.
        body = io.StringIO()
        writer = csv.DictWriter(body, stored[name][0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        same = close(fresh[name], body.getvalue(), 1e-6, 1e-6)
        print(f"{name}, blocks 0 and 1: {'ok' if same else 'DIFFERENT'}")
        ok &= same
    return ok


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--p03", type=Path, help="Git checkout with the pinned source")
    parser.add_argument("--campaign", type=Path, help="209-v1 folder, parity only")
    parser.add_argument("--output", type=Path, default=EVIDENCE)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--check", action="store_true", help="compare, write nothing")
    parser.add_argument("--reduce", action="store_true", help="rebuild summaries only")
    parser.add_argument("--failures", action="store_true", help="audit failed SVDs")
    parser.add_argument(
        "--rehearsal",
        action="store_true",
        help="blocks 0 and 1 of the OLD 209-v1 seed",
    )
    args = parser.parse_args()
    if args.check:
        raise SystemExit(0 if check(args.output, args.p03, args.workers) else 1)
    if args.reduce:
        path = args.output / "manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["sha256_of_uncompressed_text"].update(
            write_reduction(args.output, manifest["blocks"]),
        )
        path.write_text(json.dumps(manifest, indent=2) + "\n", "utf-8", newline="\n")
        return
    if args.p03 is None:
        parser.error("the run needs --p03")
    if args.failures:
        body = text(failure_audit(args.output, args.p03))
        (args.output / "failures_posthoc.csv").write_text(body, "utf-8", newline="\n")
        return
    args.output.mkdir(parents=True, exist_ok=True)
    if args.campaign:
        body = text(controls_parity(args.p03, args.campaign))
        (args.output / "controls_parity.csv").write_text(body, "utf-8", newline="\n")
        print("controls_parity.csv")
        return
    if (args.output / "blocks.csv.gz").exists():
        parser.error("the registered run exists, use --check or another --output")
    count = 2 if args.rehearsal else BLOCKS
    started = time.time()
    raw = simulate(
        frozen.SEED if args.rehearsal else SEED,
        range(count),
        args.p03,
        args.workers,
    )
    elapsed = time.time() - started
    for name, body in raw.items():
        (args.output / f"{name}.csv.gz").write_bytes(packed(body))
    digests = {
        f"{k}.csv.gz": hashlib.sha256(v.encode()).hexdigest() for k, v in raw.items()
    } | write_reduction(args.output, count)
    manifest = dict(
        protocol=SPEC["version"],
        protocol_sha256=hashlib.sha256(
            PROTOCOL.read_text(encoding="utf-8").encode(),
        ).hexdigest(),
        seed=frozen.SEED if args.rehearsal else SEED,
        blocks=count,
        records=count * len(STRATA),
        seconds=round(elapsed),
        workers=args.workers,
        python=platform.python_version(),
        numpy=np.__version__,
        platform=platform.system(),
        sha256_of_uncompressed_text=digests,
    )
    (args.output / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"{manifest['records']} records in {elapsed:.0f} s")


if __name__ == "__main__":
    main()
