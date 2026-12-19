"""Offline report of paired error, initialization, and fresh update support."""

from __future__ import annotations

import argparse
import csv
from html import escape
import json
from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
import numpy as np

from openfreqbench.application.panel_protocol import file_sha
from openfreqbench.application.panel_signals import BLOCKS, PRIMARY

LABELS = {
    "p03_full": "P03 completo",
    "p03_scalar": "P03 escalar · 60 Hz fijos",
    "p03_64": "P03 por 64",
    "p03_257": "P03 por 257",
    "backward_v1": "TKEO en flujo",
    "centered": "TKEO centrado",
    "legacy": "Registro histórico",
    "measured": "Registro con medición",
    "rising": "Ascendente P03",
    "filter": "Media de 5",
    "guard": "Espera mínima",
    "both": "Media y espera",
}
DESCRIPTIONS = [
    *(
        f"Rampa {v} Hz/s"
        for v in ("-2", "+0,25", "+0,5", "+1", "+2", "+5", "+10", "+15", "+20")
    ),
    *(f"Amplitud {v} %" for v in ("-10", "+1", "+5", "+10", "+15", "+25", "+50")),
    "Modulación AM",
    "Modulación PM",
    "AM y PM",
    "Fase +20°",
    "Fase +60°",
    "Fase -60°",
    "Armónicos 2 %",
    "Armónicos 6 %",
    "Armónicos 12 %",
    *(f"Oscilación · {db} dB" for db in (60, 50, 40, 30, 20)),
    "Escalón +1 Hz",
    "Tono de 60 Hz",
    "Interferencia 30 Hz",
    "Falla completa · 50 dB",
    "Falla completa · 30 dB",
    "Rampa y fase positiva",
    "Rampa, caída y DC",
    "Falla con fase negativa",
    "Rampa y caída",
    "Rampa y DC",
]
INK = "#153247"
COLORS = ("#00695c", "#ba4926", "#355caa", "#815398")


def _number(x):
    return f"{float(x):.4f}".replace(".", ",")


def _read(folder, name):
    with (folder / name).open(encoding="utf8", newline="") as f:
        return list(csv.DictReader(f))


def figure(folder, title, series, methods):
    fig = Figure(figsize=(12, 15), facecolor="white")
    FigureCanvasAgg(fig)
    fig.text(
        0.035,
        0.956,
        "OPENFREQBENCH    /    40 CONDICIONES    ·    60 BLOQUES",
        size=12,
        color=COLORS[0],
        weight="bold",
    )
    fig.text(0.035, 0.917, title, size=23, weight="bold", color=INK)
    fig.text(
        0.035,
        0.888,
        "Media de los errores por ensayo y proporción de actualizaciones aceptadas.",
        color=INK,
        size=13,
    )
    axes = [
        fig.add_axes([left, 0.103, width, 0.70])
        for left, width in ((0.325, 0.30), (0.69, 0.28))
    ]
    y = np.arange(40)
    for j, ax in enumerate(axes):
        for i in range(0, 40, 2):
            ax.axhspan(i - 0.5, i + 0.5, color="#f0f5f7", zorder=-2)
        for k, method in enumerate(methods):
            values = series[method][:, j]
            offset = (k - (len(methods) - 1) / 2) * 0.17
            ax.scatter(
                values,
                y + offset,
                s=24,
                marker=("o", "D", "^", "s")[k],
                color=COLORS[k],
                label=LABELS[method],
                edgecolors="white",
                linewidths=0.35,
                zorder=3,
            )
        ax.set_ylim(39.5, -0.5)
        ax.set_yticks(y)
        ax.set_yticklabels(
            (
                [
                    f"{code}    {name}"
                    for code, name in zip(PRIMARY, DESCRIPTIONS, strict=True)
                ]
                if j == 0
                else []
            ),
            color=INK,
            fontsize=10,
        )
        ax.tick_params(axis="y", length=0, pad=10)
        ax.set_xlabel(
            ("RMSE (Hz)", "Actualizaciones nuevas (%)")[j],
            color=INK,
            fontsize=11,
        )
        if "rising" in methods and j == 0:
            ax.set_xscale("log")
            ax.set_xlabel("RMSE (Hz, escala logarítmica)", color=INK)
        elif "rising" not in methods:
            ax.set_xlim(left=0)
        ax.grid(axis="x", color="#c7d4da", lw=0.65)
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.tick_params(axis="x", colors=INK, labelsize=9)
    axes[0].legend(
        loc="lower left",
        bbox_to_anchor=(-0.97, 1.015),
        ncols=len(methods),
        frameon=False,
    )
    fig.text(
        0.035,
        0.048,
        "Ventana de 500 ms posterior al evento. El RMSE incluye cada salida numérica entregada.",
        size=11,
        color=INK,
    )
    fig.text(
        0.035,
        0.027,
        "La proporción de actualizaciones usa las 5.000 muestras del tramo. Los valores retenidos no suman.",
        size=11,
        color=INK,
    )
    for ext in ("svg", "pdf", "png"):
        fig.savefig(folder / f"comparison.{ext}", dpi=135)


def render(folder):
    summary = json.loads((folder / "summary.json").read_text(encoding="utf8"))
    for filename, digest in summary["tables"].items():
        if file_sha(folder / filename) != digest:
            raise ValueError(f"Unexpected table digest for {filename}")
    rows = _read(folder, "trials.csv")
    names = summary["methods"]
    tkeo = summary["study"] == "252-v1"
    title = (
        "TKEO · Frecuencia y actualizaciones"
        if tkeo
        else "Cruces por cero · Frecuencia y actualizaciones"
    )
    plot = (
        ("backward_v1", "centered") if tkeo else ("rising", "filter", "guard", "both")
    )
    data = {}
    for r in rows:
        data.setdefault((r["method"], r["case"]), []).append(r)
    series = {}
    totals = []
    for method in names:
        pairs = []
        for case in PRIMARY:
            group = data[method, case]
            if sorted(int(row["block"]) for row in group) != list(range(BLOCKS)):
                raise ValueError("Incomplete paired records")
            err = np.mean([float(row["numeric_rmse_hz"]) for row in group])
            new = (
                np.mean([float(row["fresh_n"]) / 50 for row in group])
                if group[0]["fresh_n"]
                else np.nan
            )
            pairs.append((err, new))
        series[method] = np.array(pairs)
        avg, fresh = series[method].mean(axis=0)
        update = "—" if not np.isfinite(fresh) else _number(fresh) + " %"
        totals.append(
            f"<tr><th>{LABELS[method]}</th><td>{_number(avg)}</td><td>{update}</td></tr>",
        )
    figure(folder, title, series, plot)
    head = "".join(f"<th>{LABELS[m]}</th>" for m in names)
    body = []
    for i, (code, desc) in enumerate(zip(PRIMARY, DESCRIPTIONS, strict=True)):
        cells = "".join(f"<td>{_number(series[m][i,0])}</td>" for m in names)
        body.append(f"<tr><th>{code} · {desc}</th>{cells}</tr>")
    note = (
        "El TKEO en flujo conserva la memoria entre bloques. El control escalar de P03 "
        "entrega 60 Hz constantes. Su bajo error en señales nominales no indica seguimiento. "
        "En el método centrado se cuentan los candidatos aceptados antes del promedio móvil."
        if tkeo
        else "El registro mide semiperiodos. Las otras variantes utilizan cruces ascendentes. "
        "Una espera mínima de 125 muestras equivale a un periodo de 80 Hz. "
        "Un cruce rechazado conserva el ancla anterior."
    )
    status = (
        "Se alcanza el mínimo de cobertura común."
        if summary["paired_eligible"]
        else "Contrastes retenidos por cobertura común insuficiente."
    )
    links = "".join(
        f'<a href="{escape(name)}">{escape(name)}</a> '
        for name in ["comparison.pdf", "summary.json", *summary["tables"]]
    )
    page = f"""<!doctype html><html lang="es"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>OpenFreqBench · {title}</title><style>
body{{font:17px/1.5 system-ui;color:#153247;margin:auto;padding:3vw;max-width:1000px}}
h1,h2{{line-height:1.12;letter-spacing:-.025em}}h1{{font-size:clamp(1.7rem,4vw,3rem)}}
b,a{{color:#00695c}}a{{margin-right:1em;overflow-wrap:anywhere}}
main{{overflow-wrap:anywhere}}img{{width:100%;display:block}}.scroll{{overflow:auto}}table{{border-collapse:collapse;width:100%}}
td,th{{padding:8px;text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}}
th:first-child{{text-align:left}}tbody tr:nth-child(odd){{background:#eef4f6}}
nav{{display:flex;flex-wrap:wrap;gap:.6em}}h2{{border-top:2px solid;padding-top:1em}}
</style><main><b>OpenFreqBench / {summary['study']}</b>
<h1>{title}</h1><p>2.400 señales sintéticas · 10 kHz · 500 ms después del evento</p>
<p>{note}</p><div class="scroll" tabindex="0"><table>
<thead><tr><th>Salida</th><th>RMSE medio (Hz)</th><th>Actualizaciones</th></tr></thead>
<tbody>{''.join(totals)}</tbody></table></div>
<p>Se incluyen las inicializaciones y retenciones numéricas. El guion indica que el flujo
histórico carece de un indicador de actualización. {status} Mínimo observado de
{summary['min_observed']} sobre 5.000 muestras válidas comunes. El archivo de
contrastes usa sólo esos instantes compartidos.</p><nav>{links}</nav>
<h2>Resultados por condición</h2><a href="comparison.svg">
<img src="comparison.svg" alt="Comparativa de error y actualizaciones por condición"></a>
<h2>RMSE medio por ensayo (Hz)</h2><div class="scroll" tabindex="0"><table>
<thead><tr><th>Condición</th>{head}</tr></thead><tbody>{''.join(body)}</tbody>
</table></div></main></html>"""
    (folder / "index.html").write_text(page + "\n", encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    render(parser.parse_args().folder)
