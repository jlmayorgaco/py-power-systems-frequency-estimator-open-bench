"""Scientific plots from saved IBR traces and paired summaries."""

from __future__ import annotations

from typing import Any

from matplotlib.figure import Figure
from matplotlib.layout_engine import ConstrainedLayoutEngine
import numpy as np

from openfreqbench.stats.ibr import EKF, ZC, window_label

INK, BLUE, ORANGE, GREEN = "#182f47", "#1462aa", "#b64810", "#007469"


def _series(trace: dict[str, Any], key: str, size: int) -> np.ndarray[Any, Any]:
    values = np.asarray(trace.get(key, np.full(size, np.nan)), dtype=float).reshape(-1)
    if values.size != size:
        raise ValueError(f"Trace length mismatch for {key}")
    return values


def draw(
    params: dict[str, Any],
    trace: dict[str, Any],
    summary: dict[str, Any],
) -> Figure:
    """Draw the first realization and paired empirical quantiles without rerunning methods."""
    t = np.asarray(trace["t"], dtype=float).reshape(-1)
    if not t.size or not np.isfinite(t).all() or np.any(np.diff(t) <= 0):
        raise ValueError("Expected a finite, increasing time vector")
    elapsed = 1000 * (t - float(params["event_s"]))
    nominal = float(params["nominal_hz"])
    layout = ConstrainedLayoutEngine(h_pad=0.13, w_pad=0.18, hspace=0.04)
    fig = Figure(figsize=(11, 9.2), dpi=144, facecolor="white", layout=layout)
    mode = params.get("mode", "ramp")
    change = (
        f"Step to {float(params['post_hz']):g} Hz"
        if mode == "step" and params.get("post_hz") is not None
        else (
            f"Ramp {float(params['rocof_hz_s']):+g} Hz/s"
            if params.get("rocof_hz_s") is not None
            else str(mode).capitalize()
        )
    )
    fig.suptitle(
        f"IBR fault · {change} · seed {int(trace['seed'])}\n"
        f"Nominal {nominal:g} Hz · event {float(params['event_s']):g} s · "
        f"sag {float(params['sag_pu']):g} pu · "
        f"phase jump {np.degrees(params['phase_jump_rad']):+.1f}° · "
        f"DC {params['dc_pu']:g} pu (τ {1000 * params['dc_tau_s']:g} ms)",
        color=INK,
        fontsize=11,
        weight="bold",
        linespacing=1.5,
    )
    grid = fig.add_gridspec(
        3,
        1,
        height_ratios=(1.05, 1.25, max(1.1, len(summary) * 0.38)),
    )
    a, b, c = (fig.add_subplot(grid[i]) for i in range(3))
    for ax in (a, b, c):
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0, colors=INK, labelsize=10, pad=5)
        ax.set_axisbelow(True)
    for ax in (a, b):
        ax.grid(axis="y", color="#dce5ec", linewidth=0.7)
        ax.axvspan(-80, 0, color="#edf3f8")
        ax.axvline(0, ls="--", color=INK, lw=1)
        ax.set_xlim(-80, 350)
    a.set_title("A   Voltage [pu]", loc="left", color=INK, weight="bold", pad=10)
    a.plot(elapsed, _series(trace, "v", t.size), color=BLUE, lw=1, label="Measured")
    a.plot(
        elapsed,
        np.sin(2 * np.pi * nominal * t),
        color=GREEN,
        lw=1,
        ls="--",
        label="Undisturbed model",
    )
    a.tick_params(labelbottom=False)
    b.set_title("B   Frequency [Hz]", loc="left", color=INK, weight="bold", pad=10)
    for name, label, color in ((ZC, "Zero crossing", BLUE), (EKF, "EKF", ORANGE)):
        values = _series(trace, name, t.size)
        mask = np.asarray(
            trace.get(name + "_valid", np.zeros(t.size, dtype=bool)),
            dtype=bool,
        ).reshape(-1)
        if mask.size != t.size:
            raise ValueError(f"Trace validity length mismatch for {name}")
        b.plot(
            elapsed,
            np.where(mask & np.isfinite(values), values, np.nan),
            label=label,
            color=color,
            lw=1.3,
        )
    b.plot(
        elapsed,
        _series(trace, "reference", t.size),
        label="Reference",
        color=INK,
        lw=1.4,
        ls="--",
    )
    b.set_xlabel("Time from fault [ms]", color=INK)
    for ax in (a, b):
        ax.legend(
            loc="lower right",
            bbox_to_anchor=(1, 1),
            ncol=3,
            fontsize=9,
            frameon=False,
            borderaxespad=0,
            labelcolor=INK,
        )

    c.set_title(
        "C   Paired RMSE difference [Hz] · EKF - zero crossing",
        loc="left",
        color=INK,
        weight="bold",
        pad=10,
    )
    c.grid(axis="x", color="#dce5ec", linewidth=0.7)
    c.axvline(0, color=INK, lw=1)
    keys = list(summary)
    c.set_yticks(range(len(keys)), [window_label(key) for key in keys])
    # Text-only rows (incomplete windows) must stay inside the plot as well.
    c.set_ylim(len(keys) - 0.5, -0.5)
    c.margins(x=0.30)
    for pos, key in enumerate(keys):
        row = summary[key]
        q = row["p05_median_p95_hz"]
        if q is not None:
            lo, mid, hi = q
            color = ORANGE if mid < 0 else BLUE if mid > 0 else INK
            c.plot([lo, hi], [pos, pos], lw=3, color=color, marker="|", markersize=9)
            c.plot(mid, pos, marker="o", color=color, mec="white", ms=7)
            c.annotate(
                f"{mid:+.3f}",
                (hi, pos),
                xytext=(8, 0),
                textcoords="offset points",
                va="center",
                color=color,
                weight="bold",
                fontsize=9,
            )
        else:
            c.text(
                0.02,
                pos,
                "No valid pairs",
                transform=c.get_yaxis_transform(),
                color=INK,
            )
        c.text(
            1.01,
            pos,
            f"{row['pairs']}/{row['planned']}",
            transform=c.get_yaxis_transform(),
            ha="left",
            va="center",
            color=INK,
            fontsize=9,
            clip_on=False,
        )
    c.set_xlabel(
        "Median and 5th-95th percentiles · right column shows valid pairs",
        color=INK,
    )
    return fig
