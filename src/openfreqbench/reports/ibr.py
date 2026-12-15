"""Offline reports for saved paired IBR evidence."""

from __future__ import annotations

import base64
import csv
from hashlib import sha256
from html import escape
import json
from pathlib import Path
from typing import Any

import numpy as np

from openfreqbench.plotting.ibr import draw
from openfreqbench.stats.ibr import METHODS, summarize, window_label


def read_bundle(folder: Path) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Read and verify the legacy demonstration bundle without running estimators."""
    info = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if info["schema"] != "paired-ibr-demo-v1" or info["scenario"] != "IBR_Fault_v1":
        raise ValueError("Unsupported demo")
    for name in ("windows.csv", "first.npz"):
        if sha256((folder / name).read_bytes()).hexdigest() != info["files"][name]:
            raise ValueError(f"Checksum mismatch for {name}")
    with (folder / "windows.csv").open(encoding="utf-8", newline="") as stream:
        summary = summarize(csv.DictReader(stream), info["seeds"])
    with np.load(folder / "first.npz", allow_pickle=False) as stored:
        trace = dict(stored)
    if int(trace["seed"]) != info["seeds"][0]:
        raise ValueError("Unexpected trace seed")
    return info["parameters"], trace, summary


def _number(value: float | None) -> str:
    return "—" if value is None else f"{value:+.4g}"


def _quantile_text(values: list[float] | None) -> str:
    if values is None:
        return "Unavailable"
    return f"{_number(values[1])} [{_number(values[0])}, {_number(values[2])}]"


def _analysis_rows(summary: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for key, result in summary.items():
        for method in (*METHODS, "EKF minus zero crossing"):
            if method in METHODS:
                item = result["methods"][method]
                count, quantiles = item["valid"], item["p05_median_p95_hz"]
            else:
                count, quantiles = result["pairs"], result["p05_median_p95_hz"]
            lo, mid, hi = quantiles if quantiles is not None else (None, None, None)
            rows.append(
                {
                    "window": key,
                    "series": method,
                    "valid": count,
                    "planned": result["planned"],
                    "p05_hz": lo,
                    "median_hz": mid,
                    "p95_hz": hi,
                },
            )
    return rows


def _bootstrap_table(bootstrap: dict[str, Any], summary: dict[str, Any]) -> str:
    """Render supplied paired bootstrap intervals without recomputing statistics."""

    def number(value: Any) -> str:
        if value is None:
            return "Unavailable"
        try:
            value = float(value)
        except (TypeError, ValueError):
            return "Unavailable"
        return _number(value) if np.isfinite(value) else "Unavailable"

    rows = []
    for key, item in bootstrap.items():
        label = window_label(key) if key in summary else str(key)
        counts = [
            escape(str(item.get(field, "—")))
            for field in ("eligible", "observed", "planned")
        ]
        rows.append(
            f"<tr><th scope='row'>{escape(label)}</th>"
            f"<td>{number(item.get('mean_hz'))}</td>"
            f"<td>{number(item.get('low_hz'))} to {number(item.get('high_hz'))}</td>"
            f"<td>{counts[0]}</td><td>{counts[1]}</td><td>{counts[2]}</td></tr>",
        )
    return (
        "<section><h2>Paired bootstrap</h2>"
        "<p>Mean EKF minus zero-crossing RMSE difference in Hz. "
        "The 95% percentile interval uses 2,000 resamples by seed.</p>"
        "<div class='scroll'><table><thead><tr><th>Window</th><th>Mean [Hz]</th>"
        "<th>95% interval [Hz]</th><th>Eligible</th><th>Observed</th><th>Planned</th>"
        "</tr></thead><tbody>" + "".join(rows) + "</tbody></table></div></section>"
    )


def _html(
    params: dict[str, Any],
    trace: dict[str, Any],
    summary: dict[str, Any],
    seeds: list[int],
    provenance: dict[str, Any],
    image: bytes,
) -> str:
    def safe(value: Any) -> str:
        return escape(str(value), quote=True)

    rows = []
    for key, item in summary.items():
        cells = []
        for method in METHODS:
            values = item["methods"][method]
            cells.append(
                f"<td>{safe(_quantile_text(values['p05_median_p95_hz']))}"
                f"<small>{values['valid']} / {item['planned']} valid</small></td>",
            )
        rows.append(
            f"<tr><th scope='row'>{safe(window_label(key))}</th>{''.join(cells)}"
            f"<td>{safe(_quantile_text(item['p05_median_p95_hz']))}"
            f"<small>{item['pairs']} / {item['planned']} pairs</small></td></tr>",
        )
    details = [
        ("Experiment", provenance.get("experiment_id", "Unspecified")),
        ("Backend", provenance.get("backend", "Unspecified")),
        ("Workers", provenance.get("workers", "Unspecified")),
        ("Version", provenance.get("version", "Unspecified")),
        ("Plan SHA-256", provenance.get("plan_sha256", "Unspecified")),
        ("Trials planned", len(seeds)),
        ("First trace seed", int(trace["seed"])),
        ("Frequency mode", params.get("mode", "ramp")),
        ("Sampling rate [Hz]", params.get("fs_hz", "Unspecified")),
        ("Noise SD [pu]", params.get("noise_std_pu", "Unspecified")),
        ("Nominal frequency [Hz]", params.get("nominal_hz")),
        ("Event time [s]", params.get("event_s")),
        ("Post-fault amplitude [pu]", params.get("sag_pu")),
    ]
    metadata = "".join(
        f"<div><dt>{safe(k)}</dt><dd>{safe(v)}</dd></div>" for k, v in details
    )
    encoded = base64.b64encode(image).decode("ascii")
    bootstrap = provenance.get("bootstrap")
    bootstrap_html = (
        _bootstrap_table(bootstrap, summary) if isinstance(bootstrap, dict) else ""
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
<title>IBR fault · paired evidence</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#edf3f7;color:#182f47;font:16px/1.55 system-ui,sans-serif}}
main{{max-width:1120px;margin:auto;padding:clamp(16px,4vw,48px)}}
header{{border-top:5px solid #1462aa;padding:24px 0}}.eyebrow{{text-transform:uppercase;letter-spacing:.14em;font-size:.75rem;font-weight:750;color:#1462aa}}
h1{{font-size:clamp(2rem,5vw,3.5rem);line-height:1.08;margin:.3em 0}}h2{{margin:0 0 12px;font-size:1.35rem}}
section{{background:white;border:1px solid #d4e0e8;border-radius:12px;padding:clamp(14px,3vw,28px);margin-bottom:20px;box-shadow:0 2px 8px #182f4709}}
p{{margin:0 0 12px}}figure{{margin:0}}img{{display:block;width:100%;height:auto}}figcaption,small{{color:#455b6f;font-size:.88rem}}
dl{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;margin:0}}
dt{{font-size:.75rem;text-transform:uppercase;letter-spacing:.05em;color:#455b6f}}dd{{margin:2px 0;font-weight:600;overflow-wrap:anywhere}}
.scroll{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;white-space:nowrap}}
th,td{{text-align:left;padding:12px;border-bottom:1px solid #dce5ec}}thead{{background:#edf3f8}}small{{display:block}}
.note{{border-left:3px solid #007469;padding-left:12px}}footer{{color:#455b6f;font-size:.85rem}}
</style></head><body><main>
<header><div class="eyebrow">OpenFreqBench · paired experiment</div>
<h1>Frequency tracking across an IBR fault</h1>
<p>One simulated fault with independent noise realizations. The two estimators see identical voltages within each pair.</p></header>
<section><h2>Experiment provenance</h2><dl>{metadata}</dl></section>
<section><h2>Diagnostic figure</h2><figure>
<img alt="Voltage, frequency estimates and paired RMSE differences" src="data:image/png;base64,{encoded}">
<figcaption>First realization in panels A and B. Gaps indicate unavailable estimates. Panel C shows the median and empirical 5th-95th percentiles of within-seed differences.</figcaption>
</figure></section>
<section><h2>Window analysis</h2>
<p>Values in Hz show the median followed by the 5th and 95th percentiles. Negative paired differences favor EKF. Counts identify usable observations and complete pairs.</p>
<div class="scroll"><table><thead><tr><th>Window</th><th>Zero crossing</th><th>EKF</th><th>EKF - zero crossing</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table></div>
<p class="note">Missing and invalid scores are excluded from quantiles and remain visible in coverage counts. Percentile ranges describe trial dispersion and are not confidence intervals.</p></section>
{bootstrap_html}
<section><h2>How to interpret the results</h2><p>The windows start at the fault unless an offset is shown. The first two windows overlap. Each reported RMSE requires every sample in the window to be valid.</p>
<p>Only the noise changes across seeds. The bootstrap conditions on complete pairs. With few seeds the interval can be unstable. Check the pre-fault error before attributing a difference to the disturbance.</p></section>
<footer>Generated from saved evidence · offline report</footer>
</main></body></html>"""


def render_report(
    output: Path,
    *,
    params: dict[str, Any],
    trace: dict[str, Any],
    rows: list[dict[str, Any]],
    seeds: list[int],
    provenance: dict[str, Any],
) -> None:
    """Write an offline HTML report, figures and paired analysis from saved records."""
    summary = summarize(rows, seeds)
    fig = draw(params, trace, summary)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    for extension in ("png", "pdf", "svg"):
        fig.savefig(output / f"diagnostic.{extension}", dpi=180, facecolor="white")
    image = (output / "diagnostic.png").read_bytes()
    (output / "index.html").write_text(
        _html(params, trace, summary, seeds, provenance, image),
        encoding="utf-8",
    )
    (output / "paired.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    with (output / "window_analysis.csv").open(
        "w",
        encoding="utf-8",
        newline="",
    ) as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=(
                "window",
                "series",
                "valid",
                "planned",
                "p05_hz",
                "median_hz",
                "p95_hz",
            ),
        )
        writer.writeheader()
        writer.writerows(_analysis_rows(summary))
