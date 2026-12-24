"""Portable presentation layer for both candidate protocols. No remote assets."""

from __future__ import annotations

from html import escape

from openfreqbench.application.research import Row

_STYLE = """
*{box-sizing:border-box}
body{margin:0;color:#102e50;background:white;font:16px/1.55 system-ui,sans-serif;font-variant-numeric:tabular-nums}
main,header>div{width:min(1120px,92%);margin:auto}
header{color:white;background:#102e50;border-bottom:5px solid #a1e965;padding:1.4rem 0 1.8rem}
header small{font-weight:700;letter-spacing:.06em;color:#73e2fe}
h1,h2,h3,p,figure{margin:.5em 0}
h1{font-size:clamp(1.8rem,4vw,3.1rem);letter-spacing:-.04em;line-height:1.1}
h2{font-size:1.45rem;margin-top:1.25em}
p{max-width:90ch}
nav{display:flex;gap:.2rem 1.4rem;flex-wrap:wrap;padding:.85rem 0;border-bottom:1px solid #c4d7df}
a{color:#00617b;font-weight:600;text-underline-offset:3px}
a:focus-visible,summary:focus-visible,[tabindex]:focus-visible{outline:3px solid #be480e;outline-offset:2px}
summary{cursor:pointer;font-weight:650;padding:.7rem 0;overflow-wrap:anywhere}
details{border-top:1px solid #abc6cf;padding:0 .3rem}
details[open]>summary{color:#005b6b}
.grid{overflow:auto;max-height:35rem;margin:.55rem 0 1rem}
table{border-collapse:separate;border-spacing:0;width:100%;font-size:.91rem;white-space:nowrap;text-align:right}
caption{text-align:left;padding:.4em 0;font-weight:700}
th,td{border-bottom:1px solid #d3e0e5;padding:.45em .7em}
thead th{position:sticky;top:0;background:#e8f2f5;color:#173853}
tbody th,thead th:first-child{text-align:left}
tr.primary{background:#eef9ed}
code{overflow-wrap:anywhere;font-size:.89em}
img{display:block;width:100%;height:auto;max-width:1000px;margin:auto}
.warning{background:#fff2d6;color:#793208;padding:.7rem}
article{margin-bottom:2rem}
footer{padding:1rem 0 3rem;border-top:1px solid #abc6cf}
@media(max-width:600px){body{font-size:15px}.grid{max-height:25rem}td,th{padding:.5em}.trace img{min-width:760px}.trace{overflow:auto}}
@media print{.grid{overflow:visible;max-height:none}header{background:white;color:#102e50}nav{display:none}tr,figure{break-inside:avoid}}
"""


def _fmt(value: float | None) -> str:
    return "—" if value is None else f"{value:.5g}"


def _tex(text: str) -> str:
    return "".join(
        (
            {c: "\\" + c for c in "_&%$#{}"}.get(c, c)
            if c not in "\\^~"
            else {
                "\\": r"\textbackslash{}",
                "^": r"\textasciicircum{}",
                "~": r"\textasciitilde{}",
            }[c]
        )
        for c in text
    )


def render_table(rows: list[Row]) -> str:
    lines = [
        r"% Requires longtable. RMSE and candidate minus control differences in mHz.",
        r"% n/N is eligible/planned. Dashes indicate unavailable estimates.",
        r"\begingroup\footnotesize\setlength{\tabcolsep}{3pt}",
        r"\begin{longtable}{llrrrr}",
        r"\caption{Mean trial RMSE and candidate minus control differences "
        r"($\Delta$) in mHz. $n/N$ counts eligible versus planned trials. "
        r"Dashes indicate unavailable values.}\\",
        r"Window & Method & $n/N$ & RMSE & $\Delta$ & 95\% CI \\ \hline",
        r"\endhead",
    ]
    last = None
    for r in rows:
        if r["scenario"] != last:
            last = r["scenario"]
            lines.append(r"\multicolumn{6}{l}{\textbf{" + _tex(last) + r"}} \\*")
        bounds = (
            "--"
            if r["lo95_mhz"] is None
            else f'[{_fmt(r["lo95_mhz"])}, {_fmt(r["hi95_mhz"])}]'
        )
        cells = [
            _tex(
                (r["scenario"] + "/" if len(r["scenario"]) == 3 else "") + r["window"],
            ),
            _tex(r["method"]),
            f'{r["eligible"]}/{r["planned"]}',
            _fmt(r["mean_rmse_mhz"]),
            _fmt(r["candidate_minus_control_mhz"]),
            bounds,
        ]
        lines.append(" & ".join(cells).replace("—", "--") + r" \\")
    return "\n".join([*lines, r"\end{longtable}", r"\endgroup", ""])


def _table(rows: list[Row], title: str) -> str:
    parts = [
        f'<div class="grid" tabindex="0" role="region" aria-label="{escape(title)}"><table><caption>{escape(title)}</caption>',
        '<thead><tr><th scope="col">Method</th><th scope="col">Eligible / planned</th><th scope="col">RMSE · mHz</th>'
        '<th scope="col">Δ · mHz</th><th scope="col">95% CI · mHz</th><th scope="col">Available</th>'
        '<th scope="col">Common</th><th scope="col">Acquired · ms</th><th scope="col">Recovery · ms</th><th scope="col">Recovered / planned</th></tr></thead><tbody>',
    ]
    for r in rows:
        bounds = (
            "—"
            if r["lo95_mhz"] is None
            else f'[{_fmt(r["lo95_mhz"])}, {_fmt(r["hi95_mhz"])}]'
        )
        kind = ' class="primary"' if r["method"] == "Candidate" else ""
        steady = r["window"] == "steady"
        recovered = "n/a" if steady else f'{r["recovered"]}/{r["planned"]}'
        parts.append(
            f'<tr{kind}><th scope="row">{escape(r["method"])}</th><td>{r["eligible"]}/{r["planned"]}</td>'
            f'<td>{_fmt(r["mean_rmse_mhz"])}</td><td>{_fmt(r["candidate_minus_control_mhz"])}</td><td>{bounds}</td>'
            f'<td>{100*r["valid"]/r["expected"]:.2f}%</td><td>{100*r["common"]/r["expected"]:.2f}%</td>'
            f'<td>{_fmt(r["acquisition_ms"])}</td><td>{_fmt(r["recovery_ms"])}</td><td>{recovered}</td></tr>',
        )
    return "".join(parts) + "</tbody></table></div>"


def _case(traces: list[Row], rows: list[Row], first: bool) -> str:
    label = escape(traces[0]["label"])
    name = escape(traces[0]["scenario"])
    headline = " · ".join(
        f'{r["window"]} {_fmt(r["mean_rmse_mhz"])} mHz ({r["eligible"]}/{r["planned"]})'
        for r in rows
        if r["method"] == "Candidate"
    )
    expand = " open" if first else ""
    parts = [
        f"<details{expand}><summary>{name} · {label}<br> {headline}</summary><article>",
    ]
    for r in traces:
        role = escape(r["role"].capitalize())
        if r["block"] is None:
            parts.append(f"<p>{role} · No eligible trial</p>")
            continue
        text = f'{role} · seed {r["seed"]} · block {r["block"]} · {r["window"]} RMSE {_fmt(r["rmse_mhz"])} mHz'
        show = " open" if first and r["role"] == "first" else ""
        path = escape(r["figure"])
        parts.append(
            f'<details{show}><summary>{text}</summary><figure><div class="trace" tabindex="0" role="region" aria-label="{role} plot">'
            f'<img loading="lazy" src="{path}" alt="{label}. Candidate and reference on the recorded grid. {text}"></div>'
            f'<figcaption><a href="{path}">Open vector plot</a> · Input <code>{r["input_sha256"]}</code></figcaption></figure></details>',
        )
    for window in dict.fromkeys(r["window"] for r in rows):
        parts.append(
            _table([r for r in rows if r["window"] == window], f"{name} / {window}"),
        )
    return (
        "".join(parts)
        + '<a href="#conditions">Back to conditions</a></article></details>'
    )


def render_page(meta: Row, rows: list[Row], selection: list[Row], counts: Row) -> str:
    panel = "campaign_sha256" in meta
    protocol = (
        "The primary panel uses SeedSequence([seed, block]). Onset covers +0.1 to +20 ms and post covers +0.1 to +500 ms. "
        "Additional diagnostics split post into onset, early (+20.1 to +100 ms), recovery (+100.1 to +300 ms) and late (+300.1 to +500 ms). "
        "Each event has 300 ms of history. Selection uses post."
        if panel
        else "Each research seed is the initial seed plus the block index. The event follows 500 ms of history. "
        "One cycle and the first 100 ms overlap and include the event sample. Late covers [150, 500) ms. "
        "Steady conditions score [0.5, 2) s with no assigned event. Selection uses 100 ms or steady."
    )
    omitted = counts["omitted_candidate_windows"]
    warning = (
        f'<p class="warning">{omitted} candidate windows withheld. Inspect windows.csv for reasons.</p>'
        if omitted
        else ""
    )
    intro = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Candidate comparison · OpenFreqBench</title>
<style>{_STYLE}</style></head><body><header><div><small>OpenFreqBench / {escape(meta["profile"])}</small>
<h1>Frequency estimator comparison</h1>
{counts["scenarios"]} conditions · {meta["blocks"]} trials each · {len(meta["methods"])-1} controls · {counts["planned_trials"]:,} paired inputs</div></header>
<main><nav aria-label="Report"><a href="#conditions">Conditions</a><a href="#protocol">Protocol</a>
<a href="summary.csv">Summary CSV</a><a href="windows.csv">All windows</a><a href="selection.csv">Trace selection</a>
<a href="table.tex">LaTeX</a><a href="report.json">Manifest</a></nav>
<h2 id="conditions">Candidate error by condition</h2>
<p>Mean trial RMSE in mHz with eligible / planned counts. Expand a condition to inspect traces and compare methods.
A negative Δ favors the candidate. A dash means the value is unavailable.</p>{warning}"""
    sections = []
    for index, name in enumerate(dict.fromkeys(r["scenario"] for r in selection)):
        sections.append(
            _case(
                [r for r in selection if r["scenario"] == name],
                [r for r in rows if r["scenario"] == name],
                index == 0,
            ),
        )
    ids = "".join(
        f"<p>{label} <code>{escape(str(meta[k]))}</code></p>"
        for k, label in (
            ("candidate_sha256", "Method SHA-256"),
            ("source_sha256", "Result manifest SHA-256"),
            ("campaign_sha256", "Campaign SHA-256"),
            ("baseline_revision", "Control revision"),
            ("baseline_sha256", "Control source SHA-256"),
        )
        if k in meta
    )
    return (
        intro
        + "".join(sections)
        + f"""<footer><h2 id="protocol">Reading the measurements</h2>
<p>{protocol} Typical is the eligible trial closest to the median. Worst maximizes eligible RMSE.
Ties use the earliest block. First always retains block 0. Some roles may coincide.</p>
<p>Availability counts finite predictions with finite reference. RMSE requires at least 95% common support across all methods.
The mean uses eligible trials. Δ is candidate minus control on complete pairs. The 95% percentile intervals use 10,000 paired draws
with seed {meta["bootstrap_seed"]}, only for complete sets of at least 60 trials. No adjustment for multiple comparisons.</p>
<p>Acquisition is the median first finite output from record start, including warmup. Recovery is the median start of a confirmed
20 ms run within ±0.1 Hz on shared samples in the first 500 ms after the event. Recovery requires 95% common post-event coverage. Missing samples interrupt the run.
Both medians use confirmed times only. The same timing diagnostics repeat across windows.</p>
<p>Phase A voltage in pu and frequency in Hz are aligned on the 10 kHz source grid. The {escape(meta["mode"])} candidate
uses {"the full record" if meta["mode"]=="offline" else "the latest output per source sample"}.
No report timestamps or freshness flags are recorded. Held values can be finite. Report-time delay and estimate age are unknown.
These synthetic diagnostics do not establish PMU compliance.</p>
<h3>Provenance</h3>{ids}<p>Full control settings are in the manifest. Verification reconstructs the report from saved arrays.
It does not run the submitted method.</p><a href="#conditions">Back to conditions</a></footer></main></body></html>"""
    )
