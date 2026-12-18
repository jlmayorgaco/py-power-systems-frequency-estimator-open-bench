"""Offline inspection of delivered outputs and their corresponding coverage."""

from __future__ import annotations

from html import escape

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
import numpy as np

from openfreqbench.application.control_audit import EVENT, FS

PANELS = (
    (
        "rls",
        "composite",
        "RLS · falla compuesta",
        -10,
        60,
        "El registro actualiza cada 50 muestras. P03 proyecta el polo en cada muestra.",
    ),
    (
        "prony",
        "sag",
        "Prony · caída a 0,75 pu",
        -5,
        45,
        "La fundamental sigue en 60 Hz. El polo de mayor radio se separa del de mayor energía.",
    ),
    (
        "zcd",
        "chatter",
        "Cruces por cero · inversión de una muestra",
        8,
        52,
        "La inversión ocurre a los 11,7 ms. Un solo cruce adicional acorta el periodo estimado.",
    ),
    (
        "tkeo",
        "off_nominal",
        "TKEO · tono de 59,3 Hz",
        -200,
        -140,
        "Vista del arranque. La línea punteada muestra la ejecución escalar del control P03.",
    ),
)
INK = "#153245"
TEAL = "#007a72"
RUST = "#ae3b1e"


def _plot(output, panel):
    name, case, _, start, end, _ = panel
    fig = Figure(figsize=(8.5, 4.1), layout="constrained")
    FigureCanvasAgg(fig)
    voltage, frequency = fig.subplots(2, 1, sharex=True, height_ratios=(1, 2))
    with np.load(output / "traces" / f"{name}-{case}.npz") as points:
        x = (np.arange(len(points["time_s"])) - EVENT) * 1000 / FS
        view = (x >= start) & (x <= end)
        voltage.plot(x[view], points["voltage_pu"][view], color=INK, lw=1.4)
        frequency.plot(x[view], points["p03_hz"][view], color=RUST, label="P03", lw=2.4)
        valid = np.where(points["registry_valid"], points["registry_hz"], np.nan)
        frequency.plot(x[view], valid[view], color=TEAL, lw=2.2, label="Registro")
        frequency.plot(
            x[view],
            points["reference_hz"][view],
            color=INK,
            ls="--",
            lw=1.4,
            label="Referencia",
        )
        if name == "tkeo":
            frequency.plot(
                x[view],
                points["p03_scalar"][view],
                color="#824199",
                ls=":",
                lw=2.7,
                label="P03 escalar",
            )
        for ax in (frequency, voltage):
            ax.set_xlim(start, end)
            ax.spines[["top", "right"]].set_visible(False)
            ax.grid(True, axis="y", color="#dbe5eb", lw=0.75)
            ax.tick_params(colors=INK)
            ax.set_axisbelow(True)
            if name != "tkeo":
                ax.axvline(
                    11.7 if name == "zcd" else 0,
                    color="#596974",
                    ls=":",
                    lw=1.3,
                )
    voltage.set_ylabel("Voltaje (pu)")
    frequency.set_ylabel("Frecuencia (Hz)")
    frequency.set_xlabel("Tiempo desde la muestra 2000 (ms)")
    frequency.legend(
        loc="lower left",
        bbox_to_anchor=(0, 1.01),
        ncols=4,
        frameon=False,
        borderaxespad=0,
    )
    fig.savefig(output / f"{name}.svg", metadata={"Date": None})


def _table(rows):
    def number(value):
        if value is None:
            return "—"
        return "&lt;0,001" if 0 < value < 0.001 else f"{value:.3f}".replace(".", ",")

    head = (
        "<tr><th>Salida</th><th>Mediana</th><th>P95</th><th>Pico</th>"
        "<th>&gt; 0,5 Hz (ms)</th><th>Ausente (ms)</th></tr>"
    )
    html = []
    for row in rows:
        cells = "".join(
            f"<td>{number(row[key])}</td>"
            for key in (
                "median_hz",
                "p95_hz",
                "peak_hz",
                "over_ms",
                "missing_ms",
            )
        )
        html.append(f'<tr><th scope="row">{escape(row["output"])}</th>{cells}</tr>')
    return (
        f'<div class="scroll" tabindex="0"><table><thead>{head}</thead>'
        f'<tbody>{"".join(html)}</tbody></table></div>'
    )


def render(output, rows):
    sections = []
    for panel in PANELS:
        name, case, title, _, _, description = panel
        _plot(output, panel)
        records = [r for r in rows if r["method"] == name and r["scope"] == "own"]
        tables = []
        for key in dict.fromkeys(r["case"] for r in records):
            group = [r for r in records if r["case"] == key]
            post = _table(r for r in group if r["window"] == "post")
            pre = _table(r for r in group if r["window"] == "pre")
            opened = " open" if key == case else ""
            tables.append(
                f"<details{opened}><summary>{escape(key)}</summary>"
                f"<h3>Después de la muestra 2000</h3>{post}"
                f"<details><summary>Antes de la muestra 2000</summary>{pre}</details>"
                f'<a href="traces/{name}-{key}.npz">Descargar trazas NPZ</a></details>',
            )
        sections.append(
            f'<section id="{name}"><h2>{title}</h2><p>{description}</p>'
            f'<a href="{name}.svg"><img src="{name}.svg" alt="{title}"></a>'
            f'<h3>Errores absolutos en Hz por señal</h3>{"".join(tables)}</section>',
        )
    page = """<!doctype html><html lang="es"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>OpenFreqBench · Diagnóstico 230</title>
<style>
body{color:#153245;font:17px/1.5 system-ui;margin:auto;max-width:870px;padding:4vw}
h1,h2{line-height:1.12;letter-spacing:-.025em}h1{font-size:clamp(2rem,5vw,3.25rem)}
h3{font-size:1rem}a,strong{color:#006d63}a{margin-right:1em;text-underline-offset:.2em}
nav{display:flex;flex-wrap:wrap;gap:.7em}img{width:100%;display:block}
section{border-top:3px solid;margin:2.3em 0}summary{cursor:pointer;font-weight:600}
details{border-top:1px solid #ccd9df;padding:.5em 0}details[open]{margin-bottom:.8em}
table{font:14px/1.7 system-ui;font-variant-numeric:tabular-nums;width:100%;border-collapse:collapse}
td,th{padding:5px 9px;text-align:right;white-space:nowrap}th:first-child{text-align:left}
tbody tr:nth-child(odd){background:#eef5f6}.scroll{overflow:auto;margin-bottom:.8em}
</style><main><strong>OpenFreqBench &nbsp; / &nbsp; 230-v1</strong>
<h1>Cuatro estimadores bajo la lupa</h1>
<p>15 señales sintéticas a 10 kHz. Cada panel muestra un caso y permite abrir los demás.
Los tiempos se miden desde los 200 ms del registro. Las tablas cubren los 200 ms
anteriores y los 200 ms posteriores. El CSV separa la muestra central y añade
la comparación sobre instantes válidos comunes.</p>
<p>P03 aporta salidas finitas. El registro requiere además su indicador de validez.
Las retenciones cuentan como entrega. La banda de 0,5 Hz es diagnóstica.
Los sufijos identifican pruebas de sensibilidad, sin cambiar los controles originales.</p>
<nav><a href="#rls">RLS</a><a href="#prony">Prony</a><a href="#zcd">Cruces</a>
<a href="#tkeo">TKEO</a><a href="metrics.csv">Métricas CSV</a>
<a href="study.json">Protocolo y estados JSON</a></nav>"""
    (output / "index.html").write_text(
        page + "".join(sections) + "</main>\n",
        encoding="utf-8",
    )
