"""Self-contained offline reports from a verified local trace store."""

from __future__ import annotations

from base64 import b64encode
from html import escape
from io import BytesIO
import json
from pathlib import Path

import numpy as np

from openfreqbench.application.ports import TraceStore
from openfreqbench.plotting import estimator_comparison, mc_bands
from openfreqbench.reports.report_model import MetricRow, ReportFigure, ReportModel


def from_store(store: TraceStore) -> ReportModel:
    """Compare the two methods using the configured middle event window."""
    info = store.metadata()
    plan = info["plan"]
    seeds = tuple(plan["seeds"])
    rows = []
    figures = []
    values = {}
    masks = {}
    deltas = []
    first = None
    for seed, trial in zip(seeds, store.read(), strict=True):
        case = trial.case
        if (
            seed != case.seed
            or case.reference_hz is None
            or len(trial.predictions) != 2
        ):
            raise ValueError("Expected a paired study with aligned seeds and reference")
        left, right = trial.predictions
        if first is None:
            first = case
            methods = (left.method_id, right.method_id)
            window = left.scores[1].key
            trace = estimator_comparison.FrequencyTrace
            ref = trace(case.t_s, case.reference_hz, np.isfinite(case.reference_hz))
            estimates = {
                p.method_id: trace(case.t_s, p.frequency_hz, p.valid)
                for p in trial.predictions
            }
            figures.append(
                ReportFigure(
                    f"Frequency and signed error, seed {seed}. Gaps indicate invalid samples.",
                    estimator_comparison._build_figure(
                        ref,
                        estimates,
                        scenario_id=case.scenario_id,
                        event_s=case.event_s,
                    ),
                ),
            )
        if not np.array_equal(case.t_s, first.t_s) or methods != (
            left.method_id,
            right.method_id,
        ):
            raise ValueError("Incompatible grids or prediction order")
        for pred in trial.predictions:
            for score in pred.scores:
                rows.append(
                    MetricRow(
                        seed,
                        pred.method_id,
                        score.key,
                        score.rmse_hz,
                        score.valid,
                        score.expected,
                        score.status,
                    ),
                )
        a, b = left.scores[1], right.scores[1]
        if a.key != window or b.key != window:
            raise ValueError("Cannot pair different evaluation windows")
        deltas.append(
            (
                a.rmse_hz - b.rmse_hz
                if a.status == b.status == "ok"
                and a.rmse_hz is not None
                and b.rmse_hz is not None
                else np.nan
            ),
        )
        values[seed] = left.frequency_hz - case.reference_hz
        masks[seed] = left.valid & np.isfinite(case.reference_hz)
    if first is None:
        raise ValueError("An empty study has no comparison")
    paired = mc_bands.MCPairedDifference(seeds, np.asarray(deltas), np.isfinite(deltas))
    band = mc_bands.summarize_temporal_band(first.t_s, values, masks)
    figures.append(
        ReportFigure(
            f"{methods[0]} signed error percentiles across seeds and paired RMSE differences, {window}. "
            f"{int(paired.valid.sum())} of {len(seeds)} complete pairs.",
            mc_bands._build_figure(
                band,
                paired,
                method_label=methods[0],
                difference_label=" - ".join(methods),
                window_label=window,
            ),
        ),
    )
    return ReportModel(
        plan["experiment_id"],
        info["plan_sha256"],
        first.scenario_id,
        {"plan": plan, "provenance": info["provenance"]},
        seeds,
        tuple(rows),
        tuple(figures),
    )


def render_html(model: ReportModel, destination: Path) -> None:
    """Write standalone HTML. All labels are plain text and figures are embedded PNGs."""
    plots = []
    for plot in model.figures:
        buffer = BytesIO()
        plot.figure.savefig(buffer, format="png", dpi=150)
        encoded = b64encode(buffer.getvalue()).decode("ascii")
        caption = escape(plot.caption)
        plots.append(
            f'<figure><img alt="{caption}" src="data:image/png;base64,{encoded}"><figcaption>{caption}</figcaption></figure>',
        )
    rows = []
    for item in model.rows:
        value = "Unavailable" if item.rmse_hz is None else f"{item.rmse_hz:.8g}"
        fields = (
            item.seed,
            item.method,
            item.window,
            value,
            f"{item.valid}/{item.expected}",
            item.status,
        )
        rows.append(
            "<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in fields) + "</tr>",
        )
    settings = escape(
        json.dumps(model.configuration, indent=2, sort_keys=True, allow_nan=False),
    )
    name = escape(model.experiment_id)
    document = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
<title>{name} | OpenFreqBench</title><style>
body{{font:16px/1.5 system-ui;color:#182939;margin:auto;max-width:68rem;padding:2rem}}
h1,h2{{line-height:1.15}}small,figcaption{{color:#365c69}}pre,div{{overflow:auto}}
figure{{margin:2rem 0}}img,table{{width:100%}}table{{border-collapse:collapse;font-variant-numeric:tabular-nums}}
td,th{{border-bottom:1px solid #ccd8de;padding:.45rem;text-align:left}}th{{background:#ecf4f5}}
code{{overflow-wrap:anywhere}}@media print{{figure,tr{{break-inside:avoid}}}}
</style><main><small>OpenFreqBench / paired study</small><h1>{name}</h1>
<p>{escape(model.scenario)} · {len(model.seeds)} trials</p><p>Plan SHA-256 <code>{model.plan_sha256}</code></p>
<details><summary>Configuration and seeds</summary><p>{escape(str(model.seeds))}</p><pre>{settings}</pre></details>
{''.join(plots) or '<p>Figures unavailable</p>'}
<h2>Window scores</h2><div><table><thead><tr><th>Seed</th><th>Method</th><th>Window</th><th>RMSE (Hz)</th><th>Valid / expected</th><th>Status</th></tr></thead>
<tbody>{''.join(rows) or '<tr><td colspan="6">Scores unavailable</td></tr>'}</tbody></table></div></main></html>"""
    with destination.open("x", encoding="utf-8") as stream:
        stream.write(document)
