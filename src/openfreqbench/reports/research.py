"""Offline, accessible research figures and report from paired evidence."""

from __future__ import annotations

from collections import Counter
from html import escape
from pathlib import Path
from typing import Any

import matplotlib as mpl
from matplotlib.figure import Figure
import numpy as np

from openfreqbench.application.research_types import CASES, METHODS, Trial

_NAVY = "#18364d"
_TEAL = "#087f83"
_COLORS = (_TEAL, "#b35a27", "#515da5")
_NAMES = dict(
    zip(
        CASES,
        (
            "IBR event",
            "Gaussian 0.01 pu",
            "Gaussian 0.05 pu",
            "Rising noise",
            "Impulses",
        ),
        strict=True,
    ),
)
_PLOT_MAX = 1e100


def _save(fig: Figure, folder: Path, name: str) -> None:
    """Export editable vector graphics with stable metadata."""
    with mpl.rc_context(
        {
            "svg.hashsalt": "openfreqbench-research-v1",
            "svg.fonttype": "none",
            "font.family": "DejaVu Sans",
            "font.size": 9,
            "axes.spines.top": False,
            "axes.spines.right": False,
        },
    ):
        fig.savefig(
            folder / f"{name}.svg",
            metadata={"Date": None, "Creator": "OpenFreqBench"},
        )
        fig.savefig(
            folder / f"{name}.pdf",
            metadata={
                "CreationDate": None,
                "ModDate": None,
                "Creator": "OpenFreqBench",
            },
        )


def _style(ax: Any, xlabel: str, ylabel: str) -> None:
    ax.set(xlabel=xlabel, ylabel=ylabel)
    ax.grid(True, color="#dce6e9", linewidth=0.7)
    ax.set_axisbelow(True)


def _trace_figures(folder: Path, trial: Trial) -> None:
    t = np.asarray(trial.time)
    voltage = np.asarray(trial.voltage)
    ref = np.asarray(trial.reference)
    pred = np.asarray(trial.predictions)
    if (
        t.ndim != 1
        or voltage.shape != t.shape
        or ref.shape != t.shape
        or pred.shape != (len(METHODS), t.size)
    ):
        raise ValueError("Example arrays must share the same sample axis")
    fig = Figure(figsize=(8, 3.2), layout="constrained")
    ax = fig.subplots()
    mask = np.isfinite(t) & (t >= 0.48) & (t < 0.53)
    ax.axvspan(0.5, 0.53, color="#fcf0e4")
    ax.plot(
        t[mask],
        np.sin(120 * np.pi * t[mask]),
        color="#677b8a",
        linestyle="--",
        linewidth=1,
        label="Undisturbed 60 Hz",
    )
    ax.plot(
        t[mask],
        voltage[mask],
        color=_TEAL,
        linewidth=1.6,
        label="Observed phase A",
    )
    ax.set_xlim(0.48, 0.53)
    ax.axvline(0.5, color=_NAVY, linestyle="--", linewidth=1, label="Event at 0.5 s")
    _style(ax, "Time [s]", "Phase-A voltage [pu]")
    ax.legend(
        loc="lower center",
        bbox_to_anchor=(0.5, 1),
        ncol=3,
        fontsize=9,
        frameon=False,
    )
    _save(fig, folder, "voltage")
    fig = Figure(figsize=(8, 5.4), layout="constrained")
    axes = fig.subplots(2, 1, sharex=True)
    visible = (t >= 0.48) & (t <= 0.65)
    t, ref, pred = t[visible], ref[visible], pred[:, visible]
    axes[0].plot(t, ref, color=_NAVY, linewidth=1.8, label="Reference")
    for i, method in enumerate(METHODS):
        values = np.where(np.abs(pred[i]) <= _PLOT_MAX, pred[i], np.nan)
        # Preserve gaps. A single valid sample cannot form a line segment.
        valid = np.isfinite(values)
        alone = (
            valid
            if not valid.size
            else valid & ~np.r_[False, valid[:-1]] & ~np.r_[valid[1:], False]
        )
        if alone.any():
            axes[0].scatter(t[alone], values[alone], s=9, color=_COLORS[i])
            axes[1].scatter(
                t[alone],
                (values[alone] - ref[alone]) * 1000,
                s=9,
                color=_COLORS[i],
            )
        axes[0].plot(
            t,
            values,
            color=_COLORS[i],
            linewidth=0.9,
            alpha=0.85,
            linestyle=("-", "--", ":")[i],
            label=method,
        )
        axes[1].plot(
            t,
            (values - ref) * 1000,
            color=_COLORS[i],
            linewidth=1,
            linestyle=("-", "--", ":")[i],
            label=method,
        )
    _style(axes[0], "", "Frequency [Hz]")
    _style(axes[1], "Time [s]", "Signed error [mHz]")
    axes[1].axhline(0, color=_NAVY, linewidth=0.8)
    for axis in axes:
        axis.axvline(0.5, color=_NAVY, linestyle="--", linewidth=0.7)
        axis.set_xlim(0.48, 0.65)
    if (np.abs(pred) > _PLOT_MAX).any():
        axes[0].set_title(
            "Values above 1e100 Hz in magnitude omitted from this plot only",
            fontsize=9,
        )
    axes[0].legend(
        loc="lower center",
        bbox_to_anchor=(0.5, 1.12),
        fontsize=9,
        ncol=4,
        frameon=False,
    )
    _save(fig, folder, "tracking")


def _finite(value: Any) -> float | None:
    if isinstance(value, float | int | np.number) and np.isfinite(value):
        return float(value)
    return None


def _number(value: Any, *, signed: bool = False) -> str:
    v = _finite(value)
    return "Unavailable" if v is None else (f"{v:+.4g}" if signed else f"{v:.4g}")


def _forest(folder: Path, summary: list[dict[str, Any]]) -> None:
    usable = []
    for row in summary:
        delta, low, high = (
            _finite(row.get(k)) for k in ("delta_mhz", "low_mhz", "high_mhz")
        )
        if (
            row.get("status") == "ok"
            and delta is not None
            and low is not None
            and high is not None
        ):
            usable.append((row, delta, low, high))
    fig = Figure(figsize=(11, max(2.6, 0.34 * len(usable) + 1.3)), layout="constrained")
    ax = fig.subplots()
    ax.axvline(0, color=_NAVY, linewidth=1, linestyle="--")
    if any(max(abs(lo), abs(hi), abs(d)) > _PLOT_MAX for _, d, lo, hi in usable):
        ax.set_title(
            "Extreme intervals omitted from this plot only. See the table.",
            fontsize=9,
        )
        usable = [entry for entry in usable if max(map(abs, entry[1:])) <= _PLOT_MAX]
    ax.set_xscale("symlog", linthresh=10)
    for i, (_row, delta, low, high) in enumerate(usable):
        if i % 4 < 2:
            ax.axhspan(i - 0.5, i + 0.5, color="#eef5f5", zorder=-1)
        color, marker = (
            (_COLORS[1], "o") if _row["baseline"] == METHODS[1] else (_COLORS[2], "D")
        )
        ax.hlines(i, low, high, color=color, linewidth=1.5)
        ax.vlines([low, high], i - 0.1, i + 0.1, color=color, linewidth=1)
        ax.plot(
            delta,
            i,
            marker,
            color=color,
            markersize=5,
            fillstyle="none",
            markeredgewidth=1.2,
        )
        # Even a nonzero interval can be narrower than one screen pixel.
        label = f"{delta:+.5g}  [{low:+.5g}, {high:+.5g}]"
        ax.text(
            1.025,
            i,
            label,
            transform=ax.get_yaxis_transform(),
            va="center",
            fontsize=8.5,
            color=_NAVY,
        )

    ax.set_yticks(
        range(len(usable)),
        [
            f"{_NAMES.get(r['scenario'],r['scenario'])} · {r['window']} · {r['baseline']}"
            for r, _, _, _ in usable
        ],
    )
    if usable:
        ax.set_ylim(len(usable) - 0.5, -0.5)
        ax.text(
            1.025,
            1.025,
            "Mean [95% interval] · mHz",
            transform=ax.transAxes,
            fontsize=9,
            fontweight="bold",
            color=_NAVY,
        )
    else:
        ax.text(
            0.5,
            0.5,
            "No intervals available",
            ha="center",
            va="center",
            transform=ax.transAxes,
        )
    _style(
        ax,
        "RMSE difference [mHz] · log scale beyond ±10",
        "",
    )
    _save(fig, folder, "effects")


def _cell(value: Any) -> str:
    return escape(str(value), quote=True)


def _table(headings: tuple[str, ...], rows: list[list[str]]) -> str:
    header = "".join(f'<th scope="col">{_cell(h)}</th>' for h in headings)
    body = "".join(
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows
    )
    return f'<div class="scroll" tabindex="0"><table><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></div>'


def _effects_table(summary: list[dict[str, Any]]) -> str:
    effects = []
    for r in summary:
        coverage = _finite(r.get("min_coverage"))
        interval = (
            "Unavailable"
            if _finite(r.get("low_mhz")) is None or _finite(r.get("high_mhz")) is None
            else f"{_number(r.get('low_mhz'), signed=True)} to {_number(r.get('high_mhz'), signed=True)}"
        )
        effects.append(
            [_cell(_NAMES.get(r["scenario"], r["scenario"]))]
            + [_cell(r.get(k, "Unavailable")) for k in ("window", "baseline", "status")]
            + [
                f"{_cell(r.get('eligible', 'Unavailable'))} / {_cell(r.get('planned', 'Unavailable'))}",
                "Unavailable" if coverage is None else f"{coverage:.3%}",
                _number(r.get("candidate_mhz")),
                _number(r.get("baseline_mhz")),
                _number(r.get("delta_mhz"), signed=True),
                interval,
                _cell(str(r.get("reason") or "—").replace("_", " ").replace("|", ", ")),
            ],
        )
    return _table(
        (
            "Scenario",
            "Window",
            "Control",
            "Status",
            "Eligible / planned",
            "Min coverage",
            "Candidate RMSE [mHz]",
            "Control RMSE [mHz]",
            "Difference [mHz]",
            "95% interval [mHz]",
            "Reason",
        ),
        effects,
    )


def _diagnostics_html(results: dict[str, list[dict[str, Any]]] | None) -> str:
    if not results:
        return ""
    return f"""<section id="controls"><h2>Does the estimate track the signal?</h2>
<p><strong>Nominal</strong> always reports 60 Hz. <strong>Frozen candidate</strong> repeats the streaming output at sample 4,999 (499.9 ms). A missing sample or offline method leaves that comparison unavailable. Neither control uses the voltage after the cutoff.</p>
<p>The nominal predictor is exact in the four noise cases. Compare each window separately. A method using only the known event schedule could also score well. Lower RMSE alone cannot establish that a method uses the voltage, measures fresh data or responds in real time.</p>
<p>Candidate minus negative control, in mHz, on the original three-method intersection. Negative favors the candidate. Intervals are pointwise. <a href="controls.csv">Trials</a> · <a href="controls_summary.csv">Summary</a></p>
{_effects_table(results['controls'])}</section>
<section id="pairs"><h2>Secondary pairwise comparisons</h2>
<p>Each row uses only the candidate, the named control and the reference on common instants. The third method can be unavailable. These exploratory differences can change sign when difficult samples disappear. Never rank methods across different masks. Primary effects above keep their original three-way support.</p>
<p>The same 95% per-trial and complete-block rules apply separately to each pair. Trial data include marginal valid counts and paired sample counts. <a href="pairs.csv">Trials</a> · <a href="pairs_summary.csv">Summary</a></p>
{_effects_table(results['pairs'])}</section>
"""


def render_report(
    folder: Path,
    plan: dict[str, Any],
    rows: list[dict[str, Any]],
    summary: list[dict[str, Any]],
    example: Trial,
    diagnostics: dict[str, list[dict[str, Any]]] | None = None,
) -> None:
    """Write an offline report and vector figures beside the caller's evidence."""
    figures = folder / "figures"
    figures.mkdir(exist_ok=True)
    _trace_figures(figures, example)
    _forest(figures, summary)
    (folder / "index.html").write_bytes(
        report_html(plan, rows, summary, example, diagnostics).encode("utf-8"),
    )


def report_html(
    plan: dict[str, Any],
    rows: list[dict[str, Any]],
    summary: list[dict[str, Any]],
    example: Trial,
    diagnostics: dict[str, list[dict[str, Any]]] | None = None,
) -> str:
    """Build a deterministic view of the measured comparisons."""
    counts = Counter(row["status"] for row in summary)
    support = []
    for r in rows:
        valid, expected = _finite(r.get("valid")), _finite(r.get("expected"))
        marginal = (
            "Unavailable"
            if valid is None or not expected
            else f"{valid:.0f}/{expected:.0f} ({valid / expected:.3%})"
        )
        common = _finite(r.get("common"))
        shared = (
            "Unavailable"
            if common is None or not expected
            else f"{common:.0f}/{expected:.0f} ({common / expected:.3%})"
        )
        support.append(
            [
                _cell(r.get(k, "Unavailable"))
                for k in ("scenario", "seed", "window", "method")
            ]
            + [
                marginal,
                shared,
                _number(r.get("rmse_mhz")),
                _cell(r.get("reason") or "None"),
            ],
        )

    def figure(name: str, alt: str, caption: str) -> str:
        return (
            f'<figure><a href="figures/{name}.svg"><img src="figures/{name}.svg" alt="{_cell(alt)}"></a>'
            f'<figcaption>{_cell(caption)} · <a href="figures/{name}.pdf">Vector PDF</a> · '
            f'<a href="figures/{name}.svg">SVG</a></figcaption></figure>'
        )

    minima: dict[tuple[str, str], dict[str, float]] = {}
    for row in rows:
        if row.get("expected") and row.get("valid") is not None:
            coverage_by_method = minima.setdefault((row["scenario"], row["window"]), {})
            coverage_by_method[row["method"]] = min(
                coverage_by_method.get(row["method"], 1.0),
                row["valid"] / row["expected"],
            )
            if row.get("common") is not None:
                coverage_by_method["Shared"] = min(
                    coverage_by_method.get("Shared", 1.0),
                    row["common"] / row["expected"],
                )

    def rate(fraction: float | None) -> str:
        if fraction is None:
            return "Unavailable"
        rendered = f"{fraction:.3%}"
        return (
            f'<strong class="warn">{rendered} ↓</strong>'
            if fraction < 0.95
            else rendered
        )

    coverage_table = _table(
        ("Condition", "Window", *METHODS, "Shared"),
        [
            [_cell(_NAMES.get(s, s)), _cell(w)]
            + [rate(d.get(name)) for name in (*METHODS, "Shared")]
            for (s, w), d in minima.items()
        ],
    )

    def field(key: str) -> str:
        value = plan.get(key, "Unavailable")
        return _cell(", ".join(map(str, value)) if isinstance(value, list) else value)

    identity = "".join(
        f"<dt>{_cell(k.replace('_', ' ').title())}</dt><dd>{field(k)}</dd>"
        for k in (
            "profile",
            "mode",
            "method_sha256",
            "seed",
            "trials",
            "scenarios",
            "methods",
        )
    )
    effects_table = _effects_table(summary)
    support_table = _table(
        (
            "Scenario",
            "Seed",
            "Window",
            "Method",
            "Valid",
            "Shared",
            "RMSE [mHz]",
            "Reason",
        ),
        support,
    )
    extra_links = (
        '<a href="#controls">Negative controls</a> &nbsp; <a href="#pairs">Pairwise support</a> &nbsp; '
        if diagnostics
        else ""
    )
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src 'self' file:">
<title>Research report · OpenFreqBench</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#f3f7f7;color:#18364d;font:16px/1.6 system-ui,sans-serif}}
main{{max-width:76rem;margin:auto;padding:clamp(1rem,4vw,3rem)}}header{{border-top:5px solid #087f83;padding:1.4rem 0}}
.kicker{{color:#087579;font-weight:700;letter-spacing:.09em;text-transform:uppercase;font-size:.8rem}}
h1,h2{{line-height:1.2;letter-spacing:-.035em}}h1{{font-size:clamp(2rem,5vw,3.5rem);margin:.4rem 0}}
section{{background:white;border:1px solid #d5e2e4;border-radius:12px;margin:1.2rem 0;padding:clamp(1rem,3vw,2rem)}}
a{{color:#086b70}}figure{{margin:1rem 0}}img{{display:block;width:100%;height:auto}}figcaption,small{{color:#496171;font-size:.9rem}}
.scroll{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;font-size:.88rem;font-variant-numeric:tabular-nums}}
th,td{{padding:.6rem;text-align:left;border-bottom:1px solid #d5e2e4;vertical-align:top}}th{{background:#e7f1f1}}
dl{{display:grid;grid-template-columns:minmax(6rem,auto) 1fr;gap:.4rem 1rem}}dt{{font-weight:650}}dd{{margin:0;overflow-wrap:anywhere}}
p{{max-width:76ch}}details summary{{cursor:pointer;font-weight:650}}:focus-visible{{outline:3px solid #087f83;outline-offset:3px}}
.band{{background:#18364d;color:white;display:flex;flex-wrap:wrap;gap:.5rem 2rem;padding:.7rem 1.2rem;margin:1rem 0}}
.band strong{{font-variant-numeric:tabular-nums;font-size:1.4rem;color:#92e5dc;margin-right:.2rem}}
nav{{display:flex;flex-wrap:wrap;gap:.3rem}}h2{{margin-top:0}}figure{{overflow:auto}}.warn{{color:#994717}}.scroll+details{{margin-top:1rem}}
@media(max-width:36rem){{.band{{display:grid;grid-template-columns:1fr 1fr 1fr;gap:.4rem;font-size:.8rem;padding:.6rem}}.band strong{{display:block}}nav{{font-size:.88rem}}}}

th{{position:sticky;top:0}}.scroll{{max-height:36rem}}td:first-child{{overflow-wrap:anywhere;min-width:9rem}}
@media print{{details,figure,table,.scroll{{overflow:visible;max-height:none}}body{{font-size:10pt}}section{{break-inside:avoid}}table{{font-size:6pt}}th,td{{padding:2pt}}}}
</style></head><body><main>
<header><div class="kicker">OpenFreqBench · Research report</div><h1>Frequency estimation under disturbance</h1>
<p>{_cell(plan.get("trials","—"))} trials per condition · {_cell(plan.get("mode","—"))} candidate · 60 Hz · 10 kHz sampling</p>
<div class="band"><span><strong>{counts['ok']}</strong> with intervals</span><span><strong>{counts['diagnostic']}</strong> diagnostic</span><span><strong>{counts['withheld']}</strong> withheld</span></div>
<nav>{extra_links}<a href="#effects">Compare windows</a> &nbsp; <a href="#support">Check coverage</a> &nbsp; <a href="summary.csv">Download CSV</a></nav></header>
<details><summary>Experiment identity and files</summary><dl>{identity}<dt>Example</dt><dd>{_cell(example.scenario)} · seed {_cell(example.seed)} · {_cell(example.signal_sha256)}</dd></dl>
<p>The first planned IBR realization is shown regardless of its outcome. Offline methods receive the full record and may use future samples. Streaming methods receive samples sequentially. Comparisons across these modes are descriptive. Neither mode establishes deployment latency or commercial PMU performance.</p>
<p><a href="plan.json">Plan</a> · <a href="scores.csv">Scores</a> · <a href="summary.csv">Summary CSV</a> · <a href="summary.json">Summary JSON</a></p></details>
<section><h2>IBR event and voltage</h2><p>At 0.5 s the sinusoidal amplitude drops from 1 to 0.75 pu for the rest of the record, phase jumps by +45° and a +0.15 pu DC term decays with a 30 ms time constant. Frequency falls at 2 Hz/s until 1.5 s, then holds at 58 Hz. Gaussian noise has a standard deviation of 0.005 pu. The reference frequency follows the regular phase derivative, excluding the impulse at the phase step.</p>
{figure("voltage", "Phase-A voltage around the event at 0.5 seconds", "Event detail · voltage in per unit and time in seconds")}</section>
<section><h2>Frequency tracking</h2><p>The upper panel shows estimates and the analytical reference around the event. The lower panel shows estimate minus reference. Gaps indicate missing predictions. No time shifts are applied.</p>
{figure("tracking", "Frequency estimates and signed errors around the IBR event", "Tracking detail · signed error in millihertz")}</section>
<section id="effects"><h2>Paired window effects</h2><p>Each point is the mean of trial RMSE differences on three-way shared support. Negative differences favor the candidate. Lines show pointwise 95% percentile intervals from whole-trial bootstrap draws. The first two windows overlap. These effects describe jointly observed samples. Selective missingness can reverse the sign of a comparison even above the coverage threshold. Missing intervals or effects are withheld when evidence is insufficient.</p>
{figure("effects", "Paired RMSE differences and available confidence intervals", "Paired effects · only available intervals are plotted")}
{effects_table}</section>
{_diagnostics_html(diagnostics)}<section><h2>Signal definitions</h2><p>Each synthetic phase-A record lasts 2 s at 10 kHz with a unit sinusoidal peak and nominal frequency of 60 Hz. The noise cases use fixed Gaussian standard deviations of 0.01 and 0.05 pu, or a linear increase of 0.1 pu/s from zero. The impulse case uses independent events with probability 0.05 per sample and signed exponential amplitudes of mean magnitude 5 pu. Gaussian cases reuse standardized noise within a seed. Interpret each condition separately. A constant 60 Hz output scores zero error on the four constant-frequency noise cases. Those cases alone cannot establish tracking ability.</p>
<p>The controls use sample updates with no retrospective realignment. A held value counts as available until the estimator marks it invalid. Equal timestamps do not imply equal information age. These synthetic signals model prescribed waveforms. They cannot establish equipment conformity or predict a specific inverter response.</p></section>
<section id="support"><h2>Support and exclusions</h2><p>Windows are half-open. After the event, 1cy covers one nominal cycle, 100ms covers the first 100 ms and 150-500ms covers 150 to 500 ms. Noise cases use 0.5 to 2 s. Shared coverage must reach 95% in every planned trial for an aggregate effect. Missing values are unavailable and do not represent zero error. A missing trial, repeated input identity, failed method or insufficient shared coverage withholds its entire window comparison. Diagnostic effects have fewer than 60 distinct trials and have no interval.</p>
<h3>Minimum coverage across trials</h3><p>Each column shows the smallest fraction of available samples over all trials in the window. Minima may occur on different trials. The arrow marks coverage below 95%.</p>{coverage_table}
<details><summary>Individual trial and method evidence</summary>{support_table}</details></section>
<small>OpenFreqBench · Local synthetic evaluation · No network resources required</small>
</main></body></html>"""
    return page
