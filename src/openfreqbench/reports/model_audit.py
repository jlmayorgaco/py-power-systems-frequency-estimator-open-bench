"""Self-contained diagnostic catalog and machine-readable provenance."""

from hashlib import sha256
from html import escape
import json
from pathlib import Path
from typing import Any


def _duration(value: float | None) -> str:
    return "—" if value is None else f"{value:.3f}"


def _table(title: str, note: str, heads: tuple[str, ...], rows: list[list[Any]]) -> str:
    head = "".join(f"<th>{escape(h)}</th>" for h in heads)
    body = "".join(
        "<tr>"
        + "".join(f"<td>{'—' if v is None else escape(str(v))}</td>" for v in row)
        + "</tr>"
        for row in rows
    )
    return (
        f'<h2>{escape(title)}</h2><p>{escape(note)}</p><div tabindex="0"><table>'
        f"<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"
    )


def _evidence(models: list[dict[str, Any]]) -> str:
    """Keep exclusions, memory and held-out errors in separate tables."""
    exclusions = [
        [
            row["name"],
            row["qualification"]["status"],
            "; ".join(
                f"{r['code']}: {r['detail']}" for r in row["qualification"]["reasons"]
            ),
        ]
        for row in models
    ]
    failures = [
        [row["name"], item["stage"], item["type"], item["message"]]
        for row in models
        for item in row["failures"]
    ]
    keys = ("parameter_bytes", "fit_peak_bytes", "stream_peak_bytes")
    memory = [
        [row["name"], *((row["memory"] or {}).get(key) for key in keys)]
        for row in models
    ]
    heldout = [
        [
            row["name"],
            name,
            f"{score['valid']}/{score['traces']}",
            *(
                None if score[k] is None else f"{1e3 * score[k]:.3f}"
                for k in ("bias_hz", "rmse_hz", "max_abs_hz")
            ),
        ]
        for row in models
        for name, score in (row["heldout"] or {}).items()
    ]
    return (
        _table(
            "Accuracy eligibility",
            "Every refusal keeps its reason. Diagnostic-only models stay in this report.",
            ("Estimator", "Status", "Reasons"),
            exclusions,
        )
        + _table(
            "Failures",
            "Stages that raised an exception. The other stages and models still ran.",
            ("Estimator", "Stage", "Type", "Message"),
            failures,
        )
        + _table(
            "Memory",
            "Bytes. Peaks are Python and NumPy allocations outside the timed pass.",
            ("Estimator", "Parameters", "Fit peak", "Stream peak"),
            memory,
        )
        + _table(
            "Held-out tones",
            "Errors in mHz on the published #197 holdout. Diagnostic, not confirmation.",
            ("Estimator", "Split", "Valid", "Bias", "RMSE", "Maximum"),
            heldout,
        )
    )


def write_report(output: Path, result: dict[str, Any]) -> None:
    manifest = output / "manifest.json"
    manifest.write_text(
        json.dumps(result, allow_nan=False, indent=2) + "\n",
        encoding="utf8",
    )
    rows = []
    entries = []
    for row in result["models"]:
        name = escape(row["name"])
        status = escape(row["status"])
        note = escape(row["reason"] or row["recipe"])
        archive = row.get("archive")
        link = ""
        if archive:
            link = f'<a href="{escape(archive["file"])}">Fitted arrays (NPZ)</a>'
        rows.append(
            f'<tr><th><a href="#{name}">{name}</a></th>'
            f'<td>{escape(row["kind"])}</td><td>{status}</td>'
            f'<td>{row["window_samples"]} / {row["hop_samples"]}</td>'
            f'<td>{row["future_samples"]}</td><td>{_duration(row["preparation_ms"])}</td>'
            f'<td>{_duration(row["inference_us_per_sample"])}</td></tr>',
        )
        payload = escape(json.dumps(row, ensure_ascii=False, indent=2))
        entries.append(
            f'<section id="{name}"><h2>{name}</h2><p>{note}</p>{link}'
            f"<details><summary>Model identity and diagnostics</summary>"
            f"<pre>{payload}</pre></details></section>",
        )
    page = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>OpenFreqBench · Model audit</title>
<style>
body{max-width:74rem;margin:auto;padding:4vw 5vw;color:#143447;font:17px/1.5 system-ui}
a,b,summary{color:#006457}p{max-width:75ch}h1{font-size:clamp(2rem,4vw,3rem);line-height:1.1}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{text-align:left;white-space:nowrap;padding:.6em;border-bottom:1px solid #ccd9df}
tbody tr:nth-child(odd),pre{background:#f2f7f8}div,pre{overflow:auto}pre{padding:1rem}
section{border-top:2px solid #006457;margin:2em 0}summary{cursor:pointer}
</style><main><b>OpenFreqBench / Model audit</b><h1>What runs in each estimator?</h1>
<p>Streaming diagnostics at 10 kHz on 57, 60 and 63 Hz signals. Availability requires
finite measurements and a response to changing frequency. Held-out errors are
diagnostic and no accuracy score is issued.
Model preparation includes construction or checkpoint checks. The mean per input includes
startup, held values and Python collection. Measurements depend on the host and cache.</p>
<p><a href="manifest.json">Read the manifest</a> · <a href="SHA256SUMS">Verify files</a></p>
<div tabindex="0"><table><thead><tr><th>Estimator</th><th>Kind</th><th>Status</th>
<th>Window / hop</th><th>Future samples</th><th>Prep (ms)</th><th>µs / input</th>
</tr></thead><tbody>"""
    page += (
        "".join(rows)
        + "</tbody></table></div>"
        + _evidence(result["models"])
        + "".join(entries)
        + "</main></html>"
    )
    (output / "index.html").write_text(page, encoding="utf8")
    files = [manifest, output / "index.html", *sorted(output.glob("*.npz"))]
    (output / "SHA256SUMS").write_text(
        "".join(f"{sha256(f.read_bytes()).hexdigest()}  {f.name}\n" for f in files),
        encoding="ascii",
    )
