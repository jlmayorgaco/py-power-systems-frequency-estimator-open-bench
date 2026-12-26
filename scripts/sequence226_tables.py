"""Print the Markdown tables of study 226 from its stored evidence.

    python -m scripts.sequence226_tables > docs/next/evidencia/sequence226/tables.md
"""

from __future__ import annotations

from pathlib import Path
import sys

import numpy as np
import pandas as pd

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/next/evidencia/sequence226"
RECORD = ["nominal_hz", "carrier", "case", "method", "window"]


def number(value: float) -> str:
    """Three significant digits in mHz, or a dash for a withheld cell."""
    if not np.isfinite(value):
        return "—"
    mhz = 1e3 * value
    return f"{mhz:.0f}" if abs(mhz) >= 100 else f"{mhz:.3g}"


def markdown(title: str, rows: list[list[str]], head: list[str]) -> str:
    lines = ["| " + " | ".join(head) + " |", "| --- |" + " ---: |" * (len(head) - 1)]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return f"## {title}\n\n" + "\n".join(lines) + "\n"


def signs(frame: pd.DataFrame) -> pd.Series:
    """Classify a paired RMSE change by its pointwise interval."""
    return pd.Series(
        np.select(
            [
                frame.rmse_change.isna(),
                frame.rmse_change_hi < 0,
                frame.rmse_change_lo > 0,
            ],
            ["withheld", "lower", "higher"],
            "spans zero",
        ),
        index=frame.index,
    )


def registered(tail: pd.DataFrame, stat: str) -> list[str]:
    """Registered display for one statistic, phase a / front end."""
    out = []
    ramp = tail[tail.carrier == "ramp"]
    for window in ("settled", "rec_early"):
        for nominal in (50, 60):
            part = ramp[(ramp.window == window) & (ramp.nominal_hz == nominal)]
            cases = list(dict.fromkeys(part.case))
            rows = []
            for method, cells in part.groupby("method"):
                wide = cells.pivot(index="case", columns="track", values=stat)
                base = "abc" if method == "hann3c_sv" else "phase_a"
                rows.append(
                    [f"`{method}`"]
                    + [
                        f"{number(wide[base][c])} / {number(wide['front_end'][c])}"
                        for c in cases
                    ],
                )
            title = f"{stat} RMSE, ramp, {window}, {nominal} Hz (mHz)"
            out.append(markdown(title, rows, ["method", *cases]))
    return out


def counts(effect: pd.DataFrame) -> list[str]:
    """How many of the 17 scalar methods move in each direction."""
    front = effect[effect.contrast == "front_end"].assign(sign=signs)
    order = ["lower", "higher", "spans zero", "withheld"]
    out = []
    for carrier in ("tone", "ramp"):
        part = front[front.carrier == carrier]
        part = part[part.window.isin(["settled", "rec_early"])]
        rows = []
        for case in dict.fromkeys(part.case):
            row = [case]
            for window in ("settled", "rec_early"):
                for nominal in (50, 60):
                    cell = part[
                        (part.case == case)
                        & (part.window == window)
                        & (part.nominal_hz == nominal)
                    ]
                    found = cell.sign.value_counts()
                    row.append(" / ".join(str(found.get(s, 0)) for s in order))
            rows.append(row)
        head = [f"{w} {f}" for w in ("settled", "rec_early") for f in (50, 60)]
        title = f"front_end minus phase_a, methods {' / '.join(order)}, {carrier}"
        out.append(markdown(title, rows, ["case", *head]))
    return out


def matched(effect: pd.DataFrame) -> list[str]:
    out = []
    frame = effect[effect.contrast == "matched"]
    for carrier in ("tone", "ramp"):
        part = frame[frame.carrier == carrier].set_index(
            ["window", "nominal_hz", "case"],
        )
        rows = []
        columns = [
            (w, f) for w in ("settled", "rec_onset", "rec_early") for f in (50, 60)
        ]
        for case in dict.fromkeys(frame.case):
            row = [case]
            for w, f in columns:
                x = part.loc[(w, f, case)]
                row.append(
                    f"{number(x.rmse_change)} [{number(x.rmse_change_lo)}, "
                    f"{number(x.rmse_change_hi)}]",
                )
            rows.append(row)
        title = f"hann3c_sv, front_end minus abc, {carrier}, mean change and 95 % (mHz)"
        out.append(markdown(title, rows, ["case", *(f"{w} {f}" for w, f in columns)]))
    return out


def ratios(effect: pd.DataFrame) -> list[str]:
    out = []
    frame = effect[(effect.contrast == "ratio") & (effect.carrier == "ramp")]
    frame = frame.join(
        frame.method.str.split("@", expand=True).set_axis(["m", "t"], axis=1),
    )
    for window in ("settled", "rec_early"):
        for nominal in (50, 60):
            part = frame[(frame.window == window) & (frame.nominal_hz == nominal)]
            cases = list(dict.fromkeys(part.case))
            rows = []
            for method, cells in part.groupby("m"):
                wide = cells.pivot(index="case", columns="t", values="rmse_change")
                base = "abc" if method == "hann3c_sv" else "phase_a"
                rows.append(
                    [f"`{method}`"]
                    + [
                        f"{number(wide[base][c])} / {number(wide['front_end'][c])}"
                        for c in cases
                    ],
                )
            title = f"RMSE change against ratio_0, ramp, {window}, {nominal} Hz (mHz)"
            out.append(markdown(title, rows, ["method", *cases]))
    return out


def quadrant_spread(frame: pd.DataFrame) -> str:
    """Largest over smallest quadrant median, worst ten cells without TKEO."""
    part = frame[(frame.carrier == "ramp") & (frame.window == "rec_early")]
    part = part[part.method != "TKEO_DESA2"]
    keys = [*RECORD, "track"]
    wide = part.pivot(index=keys, columns="quadrant", values="median").dropna()
    wide["spread"] = wide.max(axis=1) / wide.min(axis=1)
    rows = [
        [
            f"{k[0]} {k[2]} `{k[3]}` {k[5]}",
            *(number(row[q]) for q in range(4)),
            f"{row['spread']:.1f}",
        ]
        for k, row in wide.nlargest(10, "spread").iterrows()
    ]
    head = ["cell", "0-90°", "90-180°", "180-270°", "270-360°", "ratio"]
    return markdown("Median RMSE by clearing quadrant, ten widest (mHz)", rows, head)


def tail_spread(tail: pd.DataFrame) -> str:
    """Cells of the registered display whose maximum exceeds four medians."""
    part = tail[(tail.carrier == "ramp") & tail.window.isin(["settled", "rec_early"])]
    part = part.assign(spread=part["max"] / part["median"])
    chosen = part[part.spread > 4].sort_values("spread", ascending=False)
    rows = [
        [f"{r.nominal_hz} {r.window} {r.case} `{r.method}` {r.track}"]
        + [
            number(chosen.at[r.Index, x])
            for x in ("mean", "median", "p95", "max", "worst3")
        ]
        for r in chosen.itertuples()
    ]
    title = f"Cells with maximum above four medians ({len(chosen)} of {len(part)}, mHz)"
    return markdown(
        title,
        rows,
        ["cell", "mean", "median", "p95", "maximum", "worst 3"],
    )


def control_tables(control: pd.DataFrame, undefined: pd.DataFrame) -> list[str]:
    key = ["nominal_hz", "carrier", "case", "method", "track", "window"]
    first = control[(control.wired == "abc")].set_index(key).rmse
    second = control[(control.wired == "acb") & (control.declared == "acb")]
    pair = pd.concat([first, second.set_index(key).rmse], axis=1, join="inner")
    gap = float((pair.iloc[:, 0] - pair.iloc[:, 1]).abs().max())
    text = f"acb declared as acb against abc: {len(pair)} cells, "
    text += f"largest RMSE difference {gap:g} Hz.\n"

    rows = []
    for (case, track), cells in control.groupby(["case", "track"]):
        if case in ("near_zero_v1", "negative_only", "wrong_order"):
            during = cells[cells.window == "settled"]
            seen = during.reported_while_undefined
            rows.append(
                [
                    f"{case} {track}",
                    str(during.rmse.notna().sum()),
                    f"{seen.min():.3f}",
                    f"{seen.max():.3f}",
                ],
            )
    head = ["control", "scored settled cells", "lowest reported", "highest reported"]
    table = markdown("Share of undefined instants with a valid report", rows, head)

    spread = undefined.groupby("track")["mean"].agg(["min", "max"])
    stochastic = [
        [track, f"{row['min']:.3f}", f"{row['max']:.3f}"]
        for track, row in spread.iterrows()
    ]
    noisy = markdown(
        "The same share in near_zero_v1 with noise, block mean",
        stochastic,
        ["track", "lowest method", "highest method"],
    )

    tone = control[(control.window == "settled") & (control.wired == "abc")]
    index = ["nominal_hz", "carrier", "method", "track"]
    skew = tone[tone.case == "skew_1"].set_index(index).rmse
    base = tone[tone.case == "balanced"].set_index(index).rmse
    change = (skew - base).abs().rename("change").reset_index()
    change = change[(change.track == "front_end")].sort_values(
        "change",
        ascending=False,
    )
    rows = [
        [f"{r.nominal_hz} {r.carrier} `{r.method}`", number(r.change)]
        for r in change.head(8).itertuples()
    ]
    title = "One sample of skew in channel b, largest front_end RMSE changes (mHz)"
    late = markdown(title, rows, ["cell", "change"])

    after = control[(control.case == "negative_only") & (control.carrier == "tone")]
    after = after[after.window == "rec_early"]
    rows = []
    for method, cells in after.groupby("method"):
        wide = cells.pivot(index="nominal_hz", columns="track", values="rmse")
        base_track = "abc" if method == "hann3c_sv" else "phase_a"
        rows.append(
            [f"`{method}`"]
            + [
                f"{number(wide[base_track][f])} / {number(wide['front_end'][f])}"
                for f in (50, 60)
            ],
        )
    title = "negative_only, tone, rec_early RMSE without noise (mHz)"
    return [
        text,
        table,
        noisy,
        late,
        markdown(title, rows, ["method", "50 Hz", "60 Hz"]),
    ]


def build(folder: Path = EVIDENCE) -> str:
    effect = pd.read_csv(folder / "effects.csv.gz")
    tail = pd.read_csv(folder / "tails.csv.gz")
    parts = [
        "# Study sequence-226-v1, tables\n",
        "Generated by `python -m scripts.sequence226_tables`. Pairs read phase_a / "
        "front_end, except `hann3c_sv`, which reads abc / front_end. The two sides "
        "of a scalar pair use one and three channels. A dash is a withheld cell. "
        "Rows are not a ranking.\n",
        *counts(effect),
        *matched(effect),
        *registered(tail, "mean"),
        *registered(tail, "median"),
        *registered(tail, "max"),
        *ratios(effect),
        tail_spread(tail),
        quadrant_spread(pd.read_csv(folder / "quadrants.csv.gz")),
        *control_tables(
            pd.read_csv(folder / "controls.csv.gz"),
            pd.read_csv(folder / "undefined.csv"),
        ),
    ]
    return "\n".join(parts)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8", newline="\n")  # type: ignore[union-attr]
    sys.stdout.write(build())
