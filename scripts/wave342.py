"""Tail errors with the phase at the event as a controlled factor (#342).

Protocol: docs/next/protocols/wave342.json, pushed before this file.

A run scores 40 noise blocks at 24 phases and writes one row per record and
method. ``--reduce`` builds every published table from those rows. ``--check``
repeats the reduction and one block. Without ``--p03`` that block uses the
diagnostic copies of ``rls`` and ``zcd`` in excursions280.py.

No output is clipped, dropped or shifted. ``update_tail_hz`` has one error per
new reading. With fewer than 100 readings it is the largest one.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
import gzip
import hashlib
import io
import json
import math
from pathlib import Path
import platform
import sys
import time
from typing import Any

import numpy as np
from scripts import excursions280 as ex, tail280 as tail
from scripts.posthoc280 import record

from openfreqbench.application import panel_signals as frozen

Floats = tail.Floats
Row = ex.Row
ROOT = ex.ROOT
EVIDENCE = ROOT / "docs/next/evidencia/wave342"
PROTOCOL = ROOT / "docs/next/protocols/wave342.json"
SPEC: dict[str, Any] = json.loads(PROTOCOL.read_text(encoding="utf-8"))
SEED, BLOCKS = SPEC["data"]["seed"], SPEC["data"]["blocks"]
PHASES: tuple[int, ...] = tuple(SPEC["data"]["phases_deg"])
STRATA = tuple(SPEC["strata"])
HYPOTHESES: dict[str, dict[str, Any]] = SPEC["primary"]["hypotheses"]
LONG, SHIFTED = 3000, 2875
RESET = 2400
NEW_ZCD = "ZeroCrossing.measured-v1"
CROSSING = ("zcd", NEW_ZCD)
FULL = ("rls", "RLS.default", "RLS.measured-joseph", *CROSSING)
SHIFTED_METHODS = tuple(SPEC["methods"]["shifted_history_methods"])
# SHA-256 of the uncompressed tables as pushed in 6e0103f, right after the run.
# The manifest could be edited together with the tables, so it is not enough.
RUN = {
    "records.csv.gz": "9fb753eb782cc6ad4ad02071605383df9053eaed37f20b1fc0ccda5a9fc962d0",
    "primary.csv": "7887fe84c5769452cb4408cb5560ae6a6fbf9ff993bc618e66c2927a401b718d",
    "paired.csv": "0cde2286bf42dcdada380ce51f7c9e6429776fc2d768c3a20d2c1b5a28c36a77",
    "phases.csv": "ccca5fcc8f8f26b660f5ec7b610575532d29d45c93b6eb6c08270392bbb4999e",
    "shares.csv": "67cb7fac104ea9a3595e288b9714f4d04e99c373fe0ffbfdf8f48062a20a8fc4",
    "starts.csv": "22a39e1b7eee75e8e720ffeadc8e95ab0f2d083b2ec1d2609ba12d41072b8063",
}
CONFIDENCE = 1 - 0.05 / len(HYPOTHESES)


# ── One record ───────────────────────────────────────────────────────────────


def updates(
    method: str,
    v: Floats,
    out: tail.Output,
) -> tuple[Floats, int]:
    """Return the samples that deliver a reading and the rejected intervals."""
    if method == "zcd":
        return ex.zcd(v)[2][1:], 0
    if out.raw is None or out.limited is None:
        raise ValueError("The method does not say when it reads")
    fresh = np.flatnonzero(np.isfinite(out.raw) & ~out.limited)
    return fresh, int(out.limited[frozen.EVENT :].sum())


def score(method: str, v: Floats, ref: Floats, out: tail.Output, skip: int) -> Row:
    """Score one record. ``skip`` samples were removed from its start."""
    span = slice(tail.FIRST - skip, tail.LAST - skip)
    error, ok = (out.hz - ref)[span], out.available[span]
    kept = np.abs(error[ok])
    row: Row = dict(
        failure=out.failure,
        missing=int((~ok).sum()),
        q99_hz=tail.worst_quantile(error, ok, 0.99),
        max_hz=float(kept.max()) if kept.size else math.nan,
    )
    if method in CROSSING:
        at, rejected = updates(method, v, out)
        at = at[at >= frozen.EVENT]
        reading = np.abs(out.hz[at] - ref[at])
        everything = np.ones(len(reading), bool)
        row.update(
            {
                name: (
                    tail.worst_quantile(reading, everything, q)
                    if len(reading)
                    else math.inf
                )
                for name, q in (
                    ("update_tail_hz", 0.99),
                    ("update_q90_hz", 0.90),
                    ("update_median_hz", 0.50),
                )
            },
            readings=len(reading),
            rejected=rejected,
        )
    return row


def execute(repo: str, method: str, t: Floats, v: Floats) -> tuple[tail.Output, float]:
    """Run one method. The gap compares a P03 control with its copy."""
    if method == "rls.reset-2400":
        hz = ex.rls(v, reset_covariance=RESET)["delivered"]
        return tail.Output(hz, None), math.nan
    if method not in ("rls", "zcd"):
        return tail.versioned(method, t, v), math.nan
    copy = ex.rls(v)["delivered"] if method == "rls" else ex.zcd(v)[0]
    if not repo:
        return tail.Output(copy, None), math.nan
    out = tail.control(Path(repo), method, t, v)
    return out, float(np.abs(out.hz - copy).max())


def block_rows(
    job: tuple[int, int, str, tuple[int, ...], tuple[str, ...]],
) -> list[Row]:
    """Score one noise block at every phase."""
    seed, block, repo, phases, strata = job
    rows: list[Row] = []
    for stratum in strata:
        noise = frozen._draws(seed, block, frozen.CONDITIONS[stratum].noise)[1]
        for phase in phases:
            v, ref = record(stratum, math.radians(phase), noise)
            arms = [(LONG, m) for m in FULL]
            if stratum == "F16":
                arms += [(LONG, "rls.reset-2400")]
                arms += [(SHIFTED, m) for m in SHIFTED_METHODS]
            for history, method in arms:
                skip = LONG - history
                x, y = v[skip:], ref[skip:]
                out, gap = execute(repo, method, np.arange(len(x)) / frozen.FS, x)
                rows.append(
                    dict(
                        stratum=stratum,
                        history=history,
                        phase_deg=phase,
                        block=block,
                        method=method,
                        **score(method, x, y, out, skip),
                        copy_gap_hz=gap,
                    ),
                )
    return rows


# ── Reduction ────────────────────────────────────────────────────────────────


def endpoint(method: str) -> str:
    return "update_tail_hz" if method in CROSSING else "q99_hz"


class Records:
    """Columns as arrays of blocks by phases, always complete."""

    def __init__(self, rows: list[dict[str, str]], blocks: int) -> None:
        self.blocks = blocks
        self._rows = {
            (
                r["stratum"],
                int(r["history"]),
                r["method"],
                int(r["block"]),
                int(r["phase_deg"]),
            ): r
            for r in rows
        }
        if len(self._rows) != len(rows):
            raise ValueError("Duplicate record")
        self.arms = list(dict.fromkeys(k[:3] for k in self._rows))

    def __call__(
        self,
        stratum: str,
        method: str,
        column: str = "",
        history: int = LONG,
    ) -> Floats:
        column = column or endpoint(method)
        return np.array(
            [
                [
                    tail.number(self._rows[stratum, history, method, b, p][column])
                    for p in PHASES
                ]
                for b in range(self.blocks)
            ],
        )

    def failures(self) -> int:
        return sum(bool(r["failure"]) for r in self._rows.values())


def distances(data: Records, method: str) -> tuple[Floats, Floats]:
    """Mean log distance of the shifted record at equal start and equal event."""
    long = np.log10(data("F16", method))
    shifted = np.log10(data("F16", method, history=SHIFTED))
    start = [PHASES.index((p - 90 + 180) % 360 - 180) for p in PHASES]
    return (
        np.abs(shifted - long[:, start]).mean(axis=1),
        np.abs(shifted - long).mean(axis=1),
    )


def differences(data: Records) -> dict[str, tuple[list[Any], Floats]]:
    """Return the labels and the block differences of each hypothesis.

    R2, R3, R4, Z1 and Z2 have one column per phase of the whole grid. Their
    registered phases are selected later.
    """
    old, new = data("F16", "rls"), data("F16", "rls.reset-2400")
    at = PHASES.index
    crest = np.minimum(old[:, at(-90)], old[:, at(90)])
    zero = np.maximum(old[:, at(-180)], old[:, at(0)])
    a, b = old[0::2], old[1::2]
    rls_start, rls_event = distances(data, "rls")
    default_start, default_event = distances(data, "RLS.default")
    crossing = tail.difference(data("F34", NEW_ZCD), data("F34", "zcd"))
    grid = list(PHASES)
    return {
        "R1": ([""], np.log10(crest / zero)[:, None]),
        "R2": (grid, np.log10(old / new)),
        "R3": (grid, 0.10 - np.abs(a - b) / np.minimum(a, b)),
        "R4": (grid, tail.difference(data("F32", "RLS.default"), data("F32", "rls"))),
        "R5": ([""], (rls_start - rls_event)[:, None]),
        "R6": ([""], (default_event - default_start)[:, None]),
        "Z1": (grid, crossing),
        "Z2": (grid, -crossing),
    }


def sign_p(d: Floats, margin: float) -> tuple[int, float]:
    wins = int((d > margin).sum())
    return wins, tail.binomial_tail(wins, len(d))


def primary(data: Records) -> list[Row]:
    rows: list[Row] = []
    for name, (labels, d) in differences(data).items():
        spec = HYPOTHESES[name]
        margin = spec["margin"]
        columns = [labels.index(p) for p in spec.get("phases", labels)]
        medians = [float(np.median(d[:, c])) for c in columns]
        # An undefined median is the least favourable of all.
        order = [-math.inf if math.isnan(m) else m for m in medians]
        worst = columns[int(np.argmin(order))]
        tests = {labels[c]: sign_p(d[:, c], margin) for c in columns}
        low, high = tail.median_interval(d[:, worst], CONFIDENCE)
        rows.append(
            dict(
                role="primary",
                hypothesis=name,
                units=len(d),
                phases=len(columns),
                margin=margin,
                least_favourable_phase_deg=labels[worst],
                in_favour_there=tests[labels[worst]][0],
                median=float(np.median(d[:, worst])),
                low=low,
                high=high,
                interval_family="99.375 % at the least favourable phase",
                mean=float(d[:, worst].mean()),
                min_over_phases=float(d[:, columns].min()),
                max_over_phases=float(d[:, columns].max()),
                fewest_in_favour=min(w for w, _ in tests.values()),
                p_one_sided=max(p for _, p in tests.values()),
                _tests=tests,
                _bounds={
                    labels[c]: tail.median_interval(d[:, c], CONFIDENCE)[1]
                    for c in columns
                },
            ),
        )
    for row, p in zip(rows, tail.holm([r["p_one_sided"] for r in rows]), strict=True):
        tests, bounds = row.pop("_tests"), row.pop("_bounds")
        # A phase is named with the strictest Holm step, never a looser one.
        failing = [k for k, (_, q) in tests.items() if q * len(rows) > 0.05]
        contradicted = [k for k in failing if bounds[k] < row["margin"]]
        row["p_holm"] = p
        row["verdict"] = "supported" if p <= 0.05 else "not supported"
        row["failing_phases_deg"] = " ".join(map(str, failing)) if p > 0.05 else ""
        row["contradicted_phases_deg"] = (
            " ".join(map(str, contradicted)) if p > 0.05 else ""
        )
    return rows


def paired(data: Records) -> list[Row]:
    rows: list[Row] = []
    for name, (labels, d) in differences(data).items():
        spec = HYPOTHESES[name]
        for c, label in enumerate(labels):
            low, high = tail.median_interval(d[:, c], 0.95)
            rows.append(
                dict(
                    role="descriptive",
                    hypothesis=name,
                    phase_deg=label,
                    registered_phase=label in spec.get("phases", labels),
                    units=len(d),
                    above_margin=sign_p(d[:, c], spec["margin"])[0],
                    margin=spec["margin"],
                    median=float(np.median(d[:, c])),
                    low=low,
                    high=high,
                    interval_family="pointwise 95 %",
                    mean=float(d[:, c].mean()),
                    min=float(d[:, c].min()),
                    max=float(d[:, c].max()),
                ),
            )
    return rows


def cells(data: Records) -> list[Row]:
    """Describe the blocks of every phase, stratum, history and method."""
    rows: list[Row] = []
    for stratum, history, method in data.arms:
        names = ["q99_hz", "max_hz", "missing"]
        if method in CROSSING:
            names += [
                "update_tail_hz",
                "update_q90_hz",
                "update_median_hz",
                "readings",
                "rejected",
            ]
        columns = {k: data(stratum, method, k, history) for k in names}
        for i, phase in enumerate(PHASES):
            row: Row = dict(
                role="descriptive",
                stratum=stratum,
                history=history,
                method=method,
                phase_deg=phase,
                registered_tail=endpoint(method),
                blocks=data.blocks,
                missing=int(columns["missing"][:, i].sum()),
            )
            for k in names:
                if k == "missing":
                    continue
                x = columns[k][:, i]
                row[f"{k}_median"] = float(np.median(x))
                if k.endswith("_hz"):
                    row[f"{k}_mean"] = float(x.mean())
                row[f"{k}_min"], row[f"{k}_max"] = float(x.min()), float(x.max())
            rows.append(row)
    return rows


def decompose(x: Floats) -> tuple[float, float, float]:
    """Shares of the sum of squares of a blocks by phases table."""
    centre = x.mean()
    total = float(((x - centre) ** 2).sum())
    phase = float(len(x) * ((x.mean(axis=0) - centre) ** 2).sum()) / total
    block = float(x.shape[1] * ((x.mean(axis=1) - centre) ** 2).sum()) / total
    return phase, block, 1 - phase - block


def shares(data: Records) -> list[Row]:
    rows: list[Row] = []
    for stratum, history, method in data.arms:
        phase, block, rest = decompose(np.log10(data(stratum, method, "", history)))
        rows.append(
            dict(
                role="descriptive",
                stratum=stratum,
                history=history,
                method=method,
                outcome=f"log10 {endpoint(method)}",
                phase_share=phase,
                block_share=block,
                remaining_share=rest,
            ),
        )
    return rows


def starts(data: Records) -> list[Row]:
    """Both distances of R5 and R6, for every method with a shifted history."""
    rows: list[Row] = []
    for method in SHIFTED_METHODS:
        start, event = distances(data, method)
        rows.append(
            dict(
                role="descriptive",
                method=method,
                blocks=data.blocks,
                equal_start_distance_median=float(np.median(start)),
                equal_start_distance_max=float(start.max()),
                equal_event_distance_median=float(np.median(event)),
                equal_event_distance_max=float(event.max()),
                closer_at_equal_event=int((event < start).sum()),
                closer_at_equal_start=int((start < event).sum()),
            ),
        )
    return rows


def reduce(rows: list[dict[str, str]], blocks: int) -> dict[str, str]:
    data = Records(rows, blocks)
    return {
        "primary.csv": ex.text(primary(data)),
        "paired.csv": ex.text(paired(data)),
        "phases.csv": ex.text(cells(data)),
        "shares.csv": ex.text(shares(data)),
        "starts.csv": ex.text(starts(data)),
    }


# ── Note ─────────────────────────────────────────────────────────────────────


def short(x: str) -> str:
    """Write a number for the note, with a decimal comma."""
    value = float(x)
    digits = 0 if value >= 100 else 1 if value >= 10 else 2 if value >= 0.1 else 4
    return f"{value:.{digits}f}".replace(".", ",")


def note_tables(folder: Path) -> dict[str, str]:
    """Return the two tables by phase of docs/next/PUNTO342.md."""
    rows = parse((folder / "phases.csv").read_text(encoding="utf-8"))
    at = {
        (r["stratum"], r["method"], int(r["phase_deg"])): r
        for r in rows
        if int(r["history"]) == LONG
    }

    def pair(stratum: str, method: str, phase: int, column: str) -> str:
        r = at[stratum, method, phase]
        return f"{short(r[column + '_median'])} / {short(r[column + '_max'])}"

    rls = [
        "| Fase | `rls`, F16: q99 | `rls`, F16: máximo por muestra |"
        " Covarianza reiniciada, F16: q99 | `RLS` por defecto, F32: q99 |"
        " `rls`, F32: q99 | `RLS.measured-joseph`, F32: q99 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    crossing = [
        "| Fase | `zcd`: cola por actualización | `zcd`: máximo por muestra |"
        " Versionado: cola por actualización | Versionado: máximo por muestra |"
        " Grupo |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for phase in PHASES:
        group = next(
            (h for h in ("Z1", "Z2") if phase in HYPOTHESES[h]["phases"]),
            "transición",
        )
        rls.append(
            f"| {phase}° | "
            + " | ".join(
                (
                    pair("F16", "rls", phase, "q99_hz"),
                    pair("F16", "rls", phase, "max_hz"),
                    pair("F16", "rls.reset-2400", phase, "q99_hz"),
                    pair("F32", "RLS.default", phase, "q99_hz"),
                    pair("F32", "rls", phase, "q99_hz"),
                    pair("F32", "RLS.measured-joseph", phase, "q99_hz"),
                ),
            )
            + " |",
        )
        crossing.append(
            f"| {phase}° | "
            + " | ".join(
                pair("F34", method, phase, column)
                for method in CROSSING
                for column in ("update_tail_hz", "max_hz")
            )
            + f" | {group} |",
        )
    return {"rls": "\n".join(rls), "crossing": "\n".join(crossing)}


# ── Files ────────────────────────────────────────────────────────────────────


def parse(body: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(body)))


def read(folder: Path) -> list[dict[str, str]]:
    return parse(gzip.decompress((folder / "records.csv.gz").read_bytes()).decode())


def simulate(seed: int, blocks: int, p03: Path | None, workers: int) -> str:
    jobs = [(seed, b, str(p03 or ""), PHASES, STRATA) for b in range(blocks)]
    rows: list[Row] = []
    with ProcessPoolExecutor(min(workers, blocks)) as pool:
        for i, part in enumerate(pool.map(block_rows, jobs), 1):
            rows.extend(part)
            print(f"{i}/{blocks} blocks", flush=True)
    return ex.text(rows)


def digest(body: str) -> str:
    return hashlib.sha256(body.encode()).hexdigest()


def same_rows(fresh: str, stored: list[dict[str, str]], p03: bool) -> bool:
    """Compare repeated records with the stored ones."""
    columns = [k for k in stored[0] if p03 or k != "copy_gap_hz"]
    new = parse(fresh)

    def body(rows: list[dict[str, str]]) -> str:
        return ex.text([{k: r[k] for k in columns} for r in rows])

    return ex.close(body(new), body(stored), 1e-5, 1e-5)


def table_digest(path: Path) -> str:
    """Digest of the uncompressed text with LF line ends."""
    body = path.read_bytes()
    if path.suffix == ".gz":
        body = gzip.decompress(body)
    return hashlib.sha256(body.replace(b"\r\n", b"\n")).hexdigest()


def audit(folder: Path) -> dict[str, bool]:
    """Compare the stored files with the run, the manifest and the records."""
    stored = read(folder)
    data = Records(stored, BLOCKS)
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    results = {
        "protocol": digest(PROTOCOL.read_text(encoding="utf-8"))
        == manifest["protocol_sha256"],
        "manifest counts": (
            manifest["seed"],
            manifest["blocks"],
            manifest["rows"],
            manifest["failures"],
        )
        == (SEED, BLOCKS, len(stored), data.failures()),
        "manifest digests": manifest["sha256_of_uncompressed_text"] == RUN,
    }
    for name, expected in RUN.items():
        results[f"{name}, as pushed after the run"] = (
            table_digest(folder / name) == expected
        )
    for name, body in reduce(stored, BLOCKS).items():
        published = (folder / name).read_text(encoding="utf-8")
        results[f"{name}, from the records"] = ex.close(body, published, 1e-9, 1e-9)
    return results


def check(folder: Path, p03: Path | None) -> bool:
    results = audit(folder)
    first = [r for r in read(folder) if r["block"] == "0"]
    fresh = simulate(SEED, 1, p03, 1)
    results["block 0 repeated"] = same_rows(fresh, first, p03 is not None)
    for name, ok in results.items():
        print(f"{name}: {'ok' if ok else 'DIFFERENT'}")
    return all(results.values())


def write_reduction(folder: Path, blocks: int) -> dict[str, str]:
    tables = reduce(read(folder), blocks)
    for name, body in tables.items():
        (folder / name).write_text(body, encoding="utf-8", newline="\n")
    return {name: digest(body) for name, body in tables.items()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--p03", type=Path, help="Git checkout with the pinned source")
    parser.add_argument("--output", type=Path, default=EVIDENCE)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--check", action="store_true", help="compare, write nothing")
    parser.add_argument(
        "--rehearsal",
        action="store_true",
        help="blocks 0 and 1 of the OLD 209-v1 seed",
    )
    parser.add_argument("--note", action="store_true", help="print the note tables")
    args = parser.parse_args()
    if args.note:
        sys.stdout.buffer.write("\n\n".join(note_tables(args.output).values()).encode())
        return
    if args.check:
        raise SystemExit(0 if check(args.output, args.p03) else 1)
    if args.p03 is None:
        parser.error("the run needs --p03")
    if (args.output / "records.csv.gz").exists():
        parser.error("the registered run exists, use --check or another --output")
    if args.rehearsal and args.output == EVIDENCE:
        parser.error("a rehearsal needs its own --output")
    seed, blocks = (frozen.SEED, 2) if args.rehearsal else (SEED, BLOCKS)
    started = time.time()
    body = simulate(seed, blocks, args.p03, args.workers)
    elapsed = time.time() - started
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "records.csv.gz").write_bytes(tail.packed(body))
    digests = {"records.csv.gz": digest(body), **write_reduction(args.output, blocks)}
    rows = parse(body)
    manifest = dict(
        protocol=SPEC["version"],
        protocol_sha256=digest(PROTOCOL.read_text(encoding="utf-8")),
        seed=seed,
        blocks=blocks,
        rows=len(rows),
        failures=Records(rows, blocks).failures(),
        largest_copy_gap_hz={
            m: max(float(r["copy_gap_hz"]) for r in rows if r["method"] == m)
            for m in ("rls", "zcd")
        },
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
    print(f"{len(rows)} rows in {elapsed:.0f} s")


if __name__ == "__main__":
    main()
