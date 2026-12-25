"""Post hoc analyses of the tail study, written after its result (#280).

Nothing here is registered or confirmatory. It reuses the draws of the study
and the diagnostic copy of the P03 RLS in excursions280.py, so it needs no P03
checkout. ``--check`` rebuilds every table and compares it.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from itertools import pairwise
import math
from pathlib import Path

import numpy as np
from scipy.stats import wilcoxon
from scripts import excursions280 as ex, tail280 as study

from openfreqbench.application import panel_signals as frozen

Floats = study.Floats
NEW_SEEDS = 12
RESETS = (500, 1500, 2000, 2400, 2800, 2999)


@contextmanager
def draws(phase: float, noise: Floats) -> Iterator[None]:
    """Feed a chosen phase and noise to the frozen generator."""
    original = frozen._draws
    frozen._draws = lambda *_: (phase, noise)
    try:
        yield
    finally:
        frozen._draws = original


def record(case: str, phase: float, noise: Floats) -> tuple[Floats, Floats]:
    with draws(phase, noise):
        _, v, ref, _ = frozen.generate(case, 0)
    return v, ref


def rls(v: Floats, reset: int | None = None) -> Floats:
    return ex.rls(v, reset_covariance=reset)["delivered"]


def zcd(v: Floats) -> Floats:
    return ex.zcd(v)[0]


def tail(hz: Floats, ref: Floats) -> tuple[float, float]:
    """q99 and maximum of the absolute error on the scored window."""
    span = slice(study.FIRST, study.LAST)
    error = (hz - ref)[span]
    everything = np.ones(len(error), bool)
    return study.worst_quantile(error, everything, 0.99), float(np.abs(error).max())


def degrees(phase: float) -> float:
    return math.degrees(phase)


def by_block() -> list[ex.Row]:
    """Repeat every block with another noise, without noise and with a reset."""
    cases: list[tuple[str, str, Callable[[Floats], Floats]]] = [
        ("F16", "rls", rls),
        ("F35", "rls", rls),
        ("F35", "zcd", zcd),
    ]
    rows: list[ex.Row] = []
    for case, method, run in cases:
        source = [
            frozen._draws(study.SEED, b, frozen.CONDITIONS[case].noise)
            for b in range(study.BLOCKS)
        ]
        for b, (phase, noise) in enumerate(source):
            other = source[(b + 1) % study.BLOCKS]

            def q99(
                p: float,
                z: Floats,
                run: Callable[[Floats], Floats] = run,
                case: str = case,
            ) -> float:
                v, ref = record(case, p, z)
                return tail(run(v), ref)[0]

            row: ex.Row = dict(
                role="post hoc",
                stratum=case,
                method=method,
                block=b,
                phase_deg=degrees(phase),
                q99_hz=q99(phase, noise),
                other_noise_q99_hz=q99(phase, other[1]),
                other_phase_q99_hz=q99(other[0], noise),
                no_noise_q99_hz=q99(phase, 0 * noise),
            )
            if method == "rls":
                v, ref = record(case, phase, noise)
                row["covariance_reset_q99_hz"] = tail(rls(v, 2999), ref)[0]
            rows.append(row)
    return rows


def factors(blocks: list[ex.Row]) -> list[ex.Row]:
    """Summarize what each replacement does to the 60 values of q99."""
    rows: list[ex.Row] = []
    for case, method in (("F16", "rls"), ("F35", "rls"), ("F35", "zcd")):
        group = [r for r in blocks if (r["stratum"], r["method"]) == (case, method)]
        base = np.array([r["q99_hz"] for r in group], dtype=float)
        for name in (
            "other_noise_q99_hz",
            "other_phase_q99_hz",
            "no_noise_q99_hz",
            "covariance_reset_q99_hz",
        ):
            if name not in group[0]:
                continue
            x = np.array([r[name] for r in group], dtype=float)
            rows.append(
                dict(
                    role="post hoc",
                    stratum=case,
                    method=method,
                    replacement=name.removesuffix("_q99_hz"),
                    blocks=len(base),
                    correlation=float(np.corrcoef(base, x)[0, 1]),
                    median_absolute_change_hz=float(np.median(np.abs(x - base))),
                    largest_absolute_change_hz=float(np.abs(x - base).max()),
                    original_median_hz=float(np.median(base)),
                    replaced_median_hz=float(np.median(x)),
                    replaced_min_hz=float(x.min()),
                    replaced_max_hz=float(x.max()),
                ),
            )
    return rows


def sweep() -> list[ex.Row]:
    """Change one factor at a time in F16 block 59 of 209-v1."""
    phase, noise = frozen._draws(frozen.SEED, 59, "white")
    rows: list[ex.Row] = []

    def add(factor: str, value: float, v: Floats, ref: Floats, reset: int | None):
        q99, peak = tail(rls(v, reset), ref)
        rows.append(
            dict(
                role="post hoc",
                factor=factor,
                value=value,
                q99_hz=q99,
                max_hz=peak,
            ),
        )

    add("none, phase in degrees", degrees(phase), *record("F16", phase, noise), None)
    for k in range(-180, 180, 15):
        v, ref = record("F16", math.radians(k), noise)
        add("phase in degrees", k, v, ref, None)
        add("phase in degrees, covariance reset at 2999", k, v, ref, 2999)
    for seed in range(NEW_SEEDS):
        z = np.random.default_rng([280, seed]).standard_normal(len(noise))
        add("noise seed", seed, *record("F16", phase, z), None)
    for at in RESETS:
        add("covariance reset at sample", at, *record("F16", phase, noise), at)
    return rows


def held_tail(data: study.Blocks) -> list[ex.Row]:
    """Compare q99 with the maximum. A held reading can fill the top 1 %."""
    rows: list[ex.Row] = []
    for s in study.STRATA:
        for m in ("zcd", "ZeroCrossing.measured-v1", "rls", "RLS.measured-joseph"):
            ratio = data(s, m, "q99_hz") / data(s, m, "max_hz")
            rows.append(
                dict(
                    role="post hoc",
                    stratum=s,
                    method=m,
                    samples_above_q99=50,
                    median_q99_over_max=float(np.median(ratio)),
                    min_q99_over_max=float(ratio.min()),
                    blocks_equal_within_1_percent=int((ratio >= 0.99).sum()),
                ),
            )
    return rows


def separation(data: study.Blocks) -> list[ex.Row]:
    """Count neighbours without separation under two descriptive criteria."""
    order, _ = study.rankings(data)
    rows: list[ex.Row] = []
    for s in study.STRATA:
        table = [r for r in order if r["stratum"] == s]
        paired = 0
        for one, two in pairwise(table):
            d = study.difference(
                data(s, two["method"], "q99_hz"),
                data(s, one["method"], "q99_hz"),
            )
            low = study.median_interval(np.where(np.isnan(d), -np.inf, d), 0.95)[0]
            paired += not low > 0
        rows.append(
            dict(
                role="post hoc",
                stratum=s,
                neighbours=len(table) - 1,
                overlapping_rank_intervals=sum(
                    not r["separated_from_next"] for r in table[:-1]
                ),
                paired_interval_reaches_zero=paired,
            ),
        )
    return rows


def noninferiority(data: study.Blocks) -> list[ex.Row]:
    """Repeat H3 with a signed-rank test. The registered sign test stands."""
    a, b = data("F32", "zcd", "q99_hz"), data("F32", study.MAIN[1][1], "q99_hz")
    margin = study.SPEC["primary"]["hypotheses"]["H3"]["margin_hz"]
    d = a + margin - b
    low, _ = study.median_interval(d, 0.9875)
    return [
        dict(
            role="post hoc",
            hypothesis="H3",
            margin_hz=margin,
            worsening_allowed_by_interval_hz=margin - low,
            wilcoxon_p_unadjusted=float(wilcoxon(d, alternative="greater").pvalue),
        ),
    ]


def tables() -> dict[str, str]:
    data = study.Blocks(study.read(ex.EVIDENCE)["blocks"], study.BLOCKS)
    blocks = by_block()
    return {
        "factors_by_block_posthoc.csv": ex.text(blocks),
        "factors_posthoc.csv": ex.text(factors(blocks)),
        "f16_sweep_posthoc.csv": ex.text(sweep()),
        "held_tail_posthoc.csv": ex.text(held_tail(data)),
        "separation_posthoc.csv": ex.text(separation(data)),
        "h3_posthoc.csv": ex.text(noninferiority(data)),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ex.EVIDENCE)
    parser.add_argument("--check", action="store_true", help="compare, write nothing")
    args = parser.parse_args()
    failed = False
    for name, body in tables().items():
        path = args.output / name
        if args.check:
            same = path.is_file() and ex.close(body, path.read_text(encoding="utf-8"))
            print(f"{name}: {'ok' if same else 'DIFFERENT'}")
            failed |= not same
        else:
            path.write_text(body, encoding="utf-8", newline="\n")
            print(name)
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
