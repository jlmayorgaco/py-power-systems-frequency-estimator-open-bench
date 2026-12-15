"""Self-contained comparison table for offline third-party predictions."""

from html import escape
from pathlib import Path
from typing import Any

from openfreqbench.stats.ibr import window_label


def _number(value: float | None) -> str:
    return "Unavailable" if value is None else f"{value:+.5g}"


def render_comparison(path: Path, data: dict[str, Any]) -> None:
    method = escape(data["method"])
    rows = []
    for baseline, windows in data["bootstrap"].items():
        for key, item in windows.items():
            interval = (
                f"{_number(item['low_hz'])} to {_number(item['high_hz'])}"
                if item["low_hz"] is not None
                else "Unavailable"
            )
            rows.append(
                f"<tr><th scope='row'>{escape(baseline)}</th><td>{escape(window_label(key))}</td>"
                f"<td>{_number(item['mean_hz'])}</td><td>{interval}</td>"
                f"<td>{item['eligible']} / {item['observed']} / {item['planned']}</td></tr>",
            )
    path.write_text(
        f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{method} · OpenFreqBench</title>
<style>
body{{margin:4vh auto;padding:1rem;max-width:64rem;font:1rem/1.6 system-ui;color:#182f47}}
main{{border-top:5px solid #1462aa}}h1{{line-height:1.2;overflow-wrap:anywhere}}
div{{overflow:auto}}table{{border-collapse:collapse;min-width:100%;font-variant-numeric:tabular-nums}}
td,th{{text-align:left;padding:.8rem;white-space:nowrap;border-bottom:1px solid #cddae6}}
thead{{background:#edf3f7}}p,small{{overflow-wrap:anywhere}}small{{color:#455b6f}}
</style><main><p>OpenFreqBench · {escape(data['experiment_id'])} · Offline predictions</p>
<h1>{method} compared with stored estimates</h1>
<p>Each difference is the RMSE for {method} minus the baseline RMSE on the same voltage.
Negative values favor {method}. The recorded frequencies do not establish online availability or latency.</p>
<div><table><thead><tr><th>Baseline</th><th>Window</th><th>Mean Δ [Hz]</th>
<th>95% interval [Hz]</th><th>Eligible / observed / planned</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div>
<p>{len(data['sources'])} CSVs received. Missing trials: {len(data['missing_seeds'])}.
Only complete pairs enter the mean. The percentile interval uses 2,000 bootstrap samples by
seed and requires at least two eligible pairs. Check coverage before comparing results.</p>
<p><a href="windows.csv">Individual scores</a> · <a href="comparison.json">Analysis and file hashes</a></p>
<small>Study manifest SHA-256 · {escape(data['manifest_sha256'])}</small></main></html>""",
        encoding="utf-8",
    )
