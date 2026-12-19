"""Informe offline del estudio Kalman 212."""

from __future__ import annotations

import argparse
import csv
from html import escape
import json
import math
from pathlib import Path
import shutil

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
import numpy as np

METHODS = ("UKF", "CKF", "EKF_Freq")
ARMS = ("default", "rms", "tuned_legacy", "tuned_rms")
LABELS = ("Original", "RMS", "Ajustado histórico", "Ajustado RMS")
COLORS = ("#526579", "#007d70", "#9d5633", "#355ab0")


def read_rows(path):
    with path.open(encoding="utf8", newline="") as stream:
        return list(csv.DictReader(stream))


def number(value, digits=3):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(value):
        return "—"
    return f"{value:.{digits}f}".replace(".", ",")


def cell_key(row):
    return int(row["nominal"]), int(row["slope"]), row["noise"]


def cell_label(key):
    nominal, slope, noise = key
    return (
        f"{nominal} Hz · {slope:+d} Hz/s · {'Limpia' if noise == 'clean' else '40 dB'}"
    )


def index_summary(rows):
    result = {}
    for row in rows:
        key = (*cell_key(row), row["method"], row["arm"])
        if key in result:
            raise ValueError(f"Duplicate summary: {key}")
        result[key] = row
    cells = sorted({key[:3] for key in result})
    if not cells:
        raise ValueError("Empty summary")
    for cell in cells:
        for method in METHODS:
            for arm in ARMS:
                if (*cell, method, arm) not in result:
                    raise ValueError(f"Missing summary: {cell}, {method}, {arm}")
    return cells, result


def canvas(width, height, title, subtitle):
    fig = Figure(figsize=(width, height), facecolor="white")
    FigureCanvasAgg(fig)
    fig.text(
        0.055,
        0.969,
        "OPENFREQBENCH   /   ESTUDIO 212",
        color="#007d70",
        weight="bold",
        size=11,
    )
    fig.text(0.055, 0.916, title, color="#17324a", weight="bold", size=20)
    fig.text(0.055, 0.875, subtitle, color="#526579", size=10)
    return fig


def save(fig, folder, name):
    fig.savefig(folder / f"{name}.png", dpi=160, facecolor="white")
    fig.savefig(folder / f"{name}.pdf", facecolor="white")


def heatmap(folder, cells, data):
    fig = canvas(
        13,
        8.5,
        "Error de frecuencia",
        "RMSE medio por ensayo elegible (Hz) · escala común",
    )
    values = np.array(
        [
            [float(data[(*c, m, a)]["rmse_hz"] or "nan") for m in METHODS for a in ARMS]
            for c in cells
        ],
    )
    ax = fig.add_axes([0.245, 0.19, 0.653, 0.636])
    image = ax.imshow(
        values,
        aspect="auto",
        cmap="YlGnBu",
        vmin=0,
        vmax=max(float(np.nanmax(values)) if np.isfinite(values).any() else 1, 1e-9),
    )
    ax.set_yticks(range(len(cells)), [cell_label(c) for c in cells], fontsize=9)
    ax.set_xticks(
        range(12),
        [LABELS[i % 4] for i in range(12)],
        rotation=48,
        ha="right",
        fontsize=8,
    )
    for x in (3.5, 7.5):
        ax.axvline(x, color="white", lw=2)
    for i, method in enumerate(METHODS):
        ax.text(
            i * 4 + 1.5,
            1.025,
            method,
            transform=ax.get_xaxis_transform(),
            ha="center",
            weight="bold",
            color="#17324a",
        )
    for i in range(len(cells)):
        for j in range(12):
            val = values[i, j]
            ax.text(
                j,
                i,
                number(val, 3),
                ha="center",
                va="center",
                fontsize=8,
                color=(
                    "white"
                    if np.isfinite(val) and val > np.nanmax(values) * 0.6
                    else "#17324a"
                ),
            )
    bar = fig.add_axes([0.915, 0.23, 0.013, 0.56])
    fig.colorbar(image, cax=bar, label="Hz")
    save(fig, folder, "error")


def paired_plot(folder, cells, pairs):
    fig = canvas(
        13,
        9,
        "Contrastes pareados",
        "Diferencia de RMSE (Hz) · intervalo puntual del 95 % · negativo favorece el brazo",
    )
    axes = [fig.add_axes([0.25 + i * 0.245, 0.12, 0.22, 0.70]) for i in range(3)]
    lookup = {(*cell_key(r), r["method"], r["arm"], r["baseline"]): r for r in pairs}
    comparisons = (("rms", "default"), ("tuned_rms", "tuned_legacy"))
    for ax, method in zip(axes, METHODS, strict=True):
        ax.axvline(0, color="#526579", lw=1)
        for k, c in enumerate(cells):
            if k % 2 == 0:
                ax.axhspan(k - 0.45, k + 0.45, color="#edf3f5", zorder=-2)
            for j, (arm, base) in enumerate(comparisons):
                row = lookup.get((*c, method, arm, base))
                if not row:
                    continue
                try:
                    d, lo, hi = (float(row[n]) for n in ("delta_hz", "lo_hz", "hi_hz"))
                except (ValueError, TypeError):
                    continue
                if np.isfinite([d, lo, hi]).all():
                    y = k + (j - 0.5) * 0.24
                    ax.plot([lo, hi], [y, y], color=COLORS[2 * j + 1], lw=1.5)
                    ax.plot(d, y, "o", color=COLORS[2 * j + 1], ms=4)
        ax.set_yticks(
            range(len(cells)),
            (
                [cell_label(c) for c in cells]
                if method == METHODS[0]
                else [""] * len(cells)
            ),
            fontsize=9,
        )
        ax.set_ylim(len(cells) - 0.5, -0.5)
        ax.set_title(method, color="#17324a", weight="bold")
        ax.set_xlabel("Δ Hz")
        ax.grid(axis="x", alpha=0.2)
    fig.text(
        0.25,
        0.045,
        "Verde · RMS - original     Azul · ajustado RMS - ajustado histórico",
        color="#17324a",
        size=10,
    )
    save(fig, folder, "contrastes")


def trace_plot(folder, study):
    files = sorted((study / "traces").glob("*.npz"))
    if not files:
        return False
    preferred = study / "traces" / "60_4_snr40_512600.npz"
    path = preferred if preferred.exists() else files[0]
    with np.load(path, allow_pickle=False) as trace:
        ref = trace["reference"].copy()
        voltage = trace["voltage"].copy() if "voltage" in trace else None
        freq = trace["frequency"].copy()
        amp = trace[
            "amplitude_used" if "amplitude_used" in trace else "amplitude"
        ].copy()
    if voltage is not None:
        fig = canvas(
            12,
            6,
            "Señal de entrada",
            f"Ensayo ilustrativo · {path.stem} · inicio de rampa en 0,2 s",
        )
        t = np.arange(ref.size) / 10000
        ax = fig.add_axes([0.09, 0.51, 0.86, 0.32])
        ax.plot(t, voltage, color=COLORS[1], lw=0.65)
        ax.set_ylabel("Tensión (p.u.)")
        ax.set_xlabel("Tiempo (s)")
        ax.axvline(0.2, color=COLORS[0], ls="--")
        ax.grid(alpha=0.2)
        ax = fig.add_axes([0.09, 0.12, 0.86, 0.28])
        ax.plot(t, ref, color=COLORS[3], lw=1.5)
        ax.set_ylabel("Referencia (Hz)")
        ax.set_xlabel("Tiempo (s)")
        ax.axvline(0.2, color=COLORS[0], ls="--")
        ax.grid(alpha=0.2)
        save(fig, folder, "entrada")
    fig = canvas(
        13,
        10,
        "Evolución de un ensayo",
        f"Traza ilustrativa · {path.stem} · error respecto a la referencia y amplitud usada",
    )
    for i, method in enumerate(METHODS):
        for j, kind in enumerate(("Error (Hz)", "Amplitud (p.u.)")):
            ax = fig.add_axes([0.09 + j * 0.48, 0.65 - i * 0.265, 0.40, 0.19])
            t = np.arange(ref.size) / 10000
            for a, label in enumerate(LABELS):
                y = freq[i, a] - ref if j == 0 else amp[i, a]
                ax.plot(t, y, color=COLORS[a], lw=0.85, label=label)
            ax.axvline(0.2, color="#526579", ls="--", lw=0.8)
            ax.set_xlim(0, 0.5)
            ax.set_title(f"{method} · {kind}", fontsize=10, color="#17324a")
            ax.grid(alpha=0.2)
            ax.set_xlabel("Tiempo (s)", fontsize=8)
    fig.legend(
        *ax.get_legend_handles_labels(),
        loc="lower center",
        ncol=4,
        frameon=False,
        fontsize=10,
    )
    save(fig, folder, "traza")
    return True


def table(headers, rows):
    head = "".join(f"<th scope='col'>{escape(h)}</th>" for h in headers)
    body = "".join(
        "<tr>"
        + "".join(
            f'<td data-name="{escape(h)}">{escape(str(v))}</td>'
            for h, v in zip(headers, row, strict=True)
        )
        + "</tr>"
        for row in rows
    )
    return f"<div class='scroll' tabindex='0'><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"


def render(study, output):
    summary = read_rows(study / "summary.csv")
    pairs = read_rows(study / "pairs.csv")
    cells, data = index_summary(summary)
    output.mkdir(parents=True, exist_ok=True)
    heatmap(output, cells, data)
    paired_plot(output, cells, pairs)
    has_trace = trace_plot(output, study)
    rows = []
    for c in cells:
        for method in METHODS:
            for a, label in zip(ARMS, LABELS, strict=True):
                r = data[(*c, method, a)]
                rows.append(
                    [
                        cell_label(c),
                        method,
                        label,
                        r["blocks"],
                        r["eligible"],
                        number(r["coverage"], 3),
                        number(r["rmse_hz"]),
                        number(r["peak_hz"]),
                        r["settled"],
                        number(r["settling_ms"], 1),
                        number(r["amp_bias_pu"], 5),
                        number(r["amp_ripple_pu"], 5),
                        number(r["frequency_ripple_hz"], 4),
                    ],
                )
    pair_rows = []
    for r in pairs:
        pair_rows.append(
            [
                cell_label(cell_key(r)),
                r["method"],
                r["arm"],
                r["baseline"],
                r["eligible"],
                number(r["delta_hz"]),
                number(r["lo_hz"]),
                number(r["hi_hz"]),
            ],
        )
    selected = json.loads((study / "selected.json").read_text(encoding="utf8"))
    params = table(
        ["Método", "q", "r"],
        [[m, selected[m]["q"], selected[m]["r"]] for m in METHODS],
    )
    trace = (
        (
            "<h2>Traza ilustrativa</h2><p>En este ensayo individual, la línea discontinua marca el inicio de la rampa.</p>"
            "<img src='traza.png' alt='Error y amplitud por método y brazo'><a href='traza.pdf'>Traza PDF</a>"
        )
        if has_trace
        else ""
    )
    if has_trace and (output / "entrada.png").exists():
        trace += "<img src='entrada.png' alt='Tensión y frecuencia de referencia del ensayo'><a href='entrada.pdf'>Entrada PDF</a>"
    if (output / "diagnostic.csv").exists() and (output / "diagnostic.png").exists():
        trace += (
            "<h2>Ensayos UKF sin cobertura suficiente</h2>"
            "<p>Diagnóstico exploratorio del primer rechazo. La curva naranja representa la frecuencia interna antes de aplicar el criterio de validez. Los valores rechazados siguen fuera del cálculo del error.</p>"
            "<img src='diagnostic.png' alt='Comparación de las frecuencias internas del UKF ajustado y original con RMS'>"
            "<a href='diagnostic.pdf'>Diagnóstico PDF</a><a href='diagnostic.csv'>Todos los rechazos UKF ajustado RMS (CSV)</a>"
        )
    totals = []
    for method in METHODS:
        for arm, label in zip(ARMS, LABELS, strict=True):
            group = [data[(*c, method, arm)] for c in cells]
            eligible = sum(int(r["eligible"]) for r in group)
            count = sum(int(r["blocks"]) for r in group)
            values = [float(r["rmse_hz"]) for r in group if r["rmse_hz"]]
            peaks = [float(r["peak_hz"]) for r in group if r["peak_hz"]]
            totals.append(
                [
                    method,
                    label,
                    f"{eligible}/{count}",
                    count - eligible,
                    number(np.mean(values) if len(values) == len(group) else None, 5),
                    number(max(peaks, default=None), 4),
                    sum(int(r["settled"]) for r in group),
                ],
            )
    shutil.copyfile(
        Path(__file__).resolve().parents[1] / "docs/guide/assets/brand.png",
        output / "brand.png",
    )
    downloads = []
    for name, label in (
        ("summary.csv", "Resultados"),
        ("pairs.csv", "Contrastes"),
        ("exploratory_methods.csv", "Entre métodos (exploratorio)"),
    ):
        if (study / name).is_file():
            if (study / name).resolve() != (output / name).resolve():
                shutil.copyfile(study / name, output / name)
            downloads.append(f'<a download href="{name}">{label} · CSV</a>')
    rejected = sum(int(r["blocks"]) - int(r["eligible"]) for r in summary)
    trials = sum(int(r["blocks"]) for r in summary)
    counts = sorted({int(r["blocks"]) for r in summary})
    repeats = str(counts[0]) if len(counts) == 1 else f"{counts[0]} a {counts[-1]}"
    page = f"""<!doctype html><html lang="es"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel=icon href=brand.png><title>OpenFreqBench · Kalman 212</title><style>
*{{box-sizing:border-box}}body{{font:16px/1.55 system-ui,sans-serif;color:#17324a;background:#f3f6f8;margin:0}}
main{{max-width:1250px;margin:auto;padding:clamp(18px,4vw,56px)}}header,section{{background:white;border:1px solid #dce5ea;border-radius:12px;padding:clamp(18px,3vw,36px);margin-bottom:20px}}
h1,h2{{line-height:1.15;letter-spacing:-.025em}}h1{{font-size:clamp(2rem,5vw,3.5rem);margin:.3em 0}}h2{{margin-top:0}}
.brand,a{{color:#007d70}}.brand{{font-weight:750;letter-spacing:.08em}}img{{width:100%;height:auto;display:block}}.scroll{{overflow:auto}}
table{{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}}th,td{{padding:10px;text-align:left;white-space:nowrap;border-bottom:1px solid #dce5ea}}th{{background:#eaf2f4}}tbody tr:nth-child(even){{background:#f5f8fa}}
a{{margin-right:1em}}p{{max-width:85ch}}summary{{cursor:pointer;font-weight:650}}.muted{{color:#526579}}
header{{border-top:4px solid #17385f}}.brand{{display:flex;align-items:center;justify-content:space-between;font-size:.8rem}}
.brand img{{width:102px}}.brand span{{text-align:right}}
nav{{display:flex;gap:.7em 1.2em;flex-wrap:wrap;margin:1rem 0}}nav a{{text-underline-offset:.25em;font-size:.93rem}}
.facts{{display:flex;gap:.6rem 1.5rem;flex-wrap:wrap;border-top:1px solid #b8d0d8;padding-top:1rem;color:#475d73}}
.facts strong{{display:block;color:#17385f;font-size:1.7rem;line-height:1.2}}.warn strong{{color:#a44523}}
details{{margin-top:1em}}summary{{padding-bottom:.6em}}.scroll:focus-visible{{outline:3px solid #007d70;outline-offset:-3px}}
@media(max-width:880px){{main{{padding:10px}}header,section{{padding:16px}}.brand img{{width:86px}}
h1{{font-size:clamp(1.9rem,7vw,2.75rem)}}.facts{{font-size:.9rem}}.facts strong{{font-size:1.4rem}}
.scroll table,.scroll tbody{{display:block}}.scroll thead{{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}}
.scroll tr{{display:block;padding:8px;border-top:2px solid #cadde4}}
.scroll td{{display:flex;flex-wrap:wrap;justify-content:space-between;gap:.2em .7em;padding:3px 0;white-space:normal;overflow-wrap:anywhere;font-weight:600}}
.scroll td::before{{content:attr(data-name);font-weight:400;color:#475d73}}
.scroll td:first-child{{color:#007d70}}.scroll td:last-child{{border-bottom:0}}}}
</style><main><header><div class="brand"><img src="brand.png" alt="OpenFreqBench"><span>ESTUDIO 212<br>UKF · CKF · EKF</span></div><h1>Calibración de filtros Kalman</h1>
<p>Comparación de amplitud histórica y RMS, con y sin ajuste de parámetros. Señales sintéticas a 10 kHz, con frecuencias nominales de 50 y 60 Hz.</p>
<p class="muted">Ventana de puntuación [0,2; 0,5) s · inicio a nominal - 0,5 Hz · rampas desde 0,2 s.</p>
<div class="facts"><div><strong>{len(cells)}</strong>condiciones</div><div><strong>{repeats}</strong>repeticiones</div><div><strong>{format(trials,',').replace(',',' ')}</strong>evaluaciones</div><div class="warn"><strong>{rejected}</strong>sin cobertura suficiente</div></div>
<nav><a href="#map">Mapa de error</a><a href="#pairs">Contrastes</a><a href="#trace">Trazas</a><a href="#data">Tablas y CSV</a></nav></header>
<section><h2>Precisión y disponibilidad</h2>
<p>Las {len(cells)} condiciones pesan lo mismo. Lea el RMSE junto a los ensayos sin cobertura suficiente. Los cálculos de error excluyen esos ensayos. Cada semilla se repite entre condiciones.</p>
{table(["Método","Variante","Elegibles","Excluidos","RMSE medio (Hz)","Pico (Hz)","Asentados"],totals)}</section>
<section><h2>Protocolo</h2><p>El parámetro q es la desviación de la innovación de frecuencia angular por paso (rad/s). La varianza de medición r se expresa en pu². El RMS estima el pico a partir del ciclo nominal anterior mediante √(2·media(v²)). Los brazos históricos usan rectificación absoluta. Los parámetros ajustados se seleccionaron solo en calibración. Los valores predeterminados se conservan.</p>
{params}<p>La cobertura es la fracción de muestras válidas posteriores al evento. Se requieren al menos 95 % por ensayo para resumir métricas. El pico es el máximo entre ensayos elegibles. El asentamiento exige 200 muestras consecutivas válidas con error absoluto ≤ 0,1 Hz. Se informa la mediana entre ensayos asentados.</p>
<p>El sesgo y la ondulación de amplitud se calculan en [0,1; 0,2) s. La ondulación de frecuencia es la desviación estándar del error antes del evento. Los resultados corresponden a estas condiciones simuladas y no establecen desempeño en campo.</p></section>
<section id='map'><h2>Error por condición</h2><img src="error.png" alt="Mapa de RMSE por condición y brazo"><a href="error.pdf">PDF</a></section>
<section id='pairs'><h2>Contrastes pareados</h2><p>Las diferencias se calculan sobre semillas comunes dentro de cada método. Los intervalos bootstrap son puntuales y se omiten con menos de 57 pares elegibles. No se corrigen por comparaciones múltiples.</p>
<img src="contrastes.png" alt="Intervalos de diferencias pareadas"><a href="contrastes.pdf">PDF</a></section>
<section id='trace'>{trace}</section>
<section id='data'><h2>Resultados detallados</h2><nav>{''.join(downloads)}</nav><details><summary>Resumen por condición y brazo</summary>
{table(["Condición", "Método", "Brazo", "Ensayos", "Elegibles", "Cobertura", "RMSE Hz", "Pico Hz", "Asentados", "Mediana ms", "Sesgo pu", "Rizado pu", "Rizado Hz"], rows)}</details>
<details><summary>Contrastes completos</summary>{table(["Condición", "Método", "Brazo", "Base", "Pares", "Δ Hz", "Inferior Hz", "Superior Hz"], pair_rows)}</details></section></main></html>"""
    (output / "index.html").write_text(page, encoding="utf8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    render(args.study, args.output)


if __name__ == "__main__":
    main()
