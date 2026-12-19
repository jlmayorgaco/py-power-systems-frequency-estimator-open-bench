"""Gráficas offline del estudio de PLL tipo III · #228."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
import numpy as np

CASES = ("tone", "minus2", "plus2", "down", "up", "jump", "sag", "dropout")
LABELS = (
    "Tono",
    "Desvío -2 Hz",
    "Desvío +2 Hz",
    "Rampa descendente",
    "Rampa ascendente",
    "Salto",
    "Hueco de amplitud",
    "Pérdida",
)
INK = "#17354b"
COLORS = ("#526579", "#007d70", "#355ab0")


def figure(width, height, title, subtitle):
    fig = Figure(figsize=(width, height), facecolor="white")
    FigureCanvasAgg(fig)
    fig.text(
        0.055,
        0.96,
        "OPENFREQBENCH   /   ESTUDIO 228",
        color=COLORS[1],
        weight="bold",
        size=11,
    )
    fig.text(0.055, 0.915, title, color=INK, weight="bold", size=20)
    fig.text(0.055, 0.875, subtitle, color=COLORS[0], size=10)
    return fig


def save(fig, folder, stem):
    fig.savefig(folder / f"{stem}.png", dpi=160)
    fig.savefig(
        folder / f"{stem}.pdf",
        metadata={"CreationDate": None, "ModDate": None},
    )


def numeric(value):
    try:
        value = float(value)
    except (ValueError, TypeError):
        return np.nan
    return value if np.isfinite(value) else np.nan


def load_summary(study):
    with (study / "summary.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    index = {}
    for row in rows:
        key = int(row["nominal"]), row["case"]
        if key in index:
            raise ValueError(f"Resumen duplicado: {key}")
        index[key] = row
    expected = {(n, c) for n in (50, 60) for c in CASES}
    if set(index) != expected:
        raise ValueError("El resumen debe incluir las 16 condiciones previstas")
    return index


def comparison(folder, index):
    fig = figure(
        13,
        9,
        "Error sobre soporte compartido",
        "Media del RMSE por ensayo y máximo absoluto · RMSE lineal hasta 0,05 Hz y logarítmico después · sin punto si faltan pares",
    )
    for col, nominal in enumerate((50, 60)):
        for row, field in enumerate(("rmse", "peak")):
            ax = fig.add_axes([0.17 + col * 0.43, 0.535 - row * 0.39, 0.37, 0.268])
            y = np.arange(len(CASES))
            for k, (suffix, label) in enumerate(
                (("plain_hz", "PLL PI"), ("type3_hz", "PLL tipo III")),
            ):
                x = [numeric(index[nominal, c][f"{field}_{suffix}"]) for c in CASES]
                ax.plot(
                    x,
                    y + (k - 0.5) * 0.22,
                    "o",
                    color=COLORS[k],
                    ms=5,
                    label=label,
                )
            ax.set_yticks(y, LABELS if col == 0 else [""] * len(y), fontsize=9)
            ax.set_ylim(len(y) - 0.5, -0.5)
            ax.set_title(
                f"{nominal} Hz · {'RMSE' if field == 'rmse' else 'Pico'}",
                color=INK,
                fontsize=11,
            )
            ax.set_xlabel("Hz")
            if field == "rmse":
                ax.set_xscale("symlog", linthresh=0.05)
                ax.set_xticks(
                    [0, 0.02, 0.04, 0.1, 0.5, 1.0, 1.5],
                    ["0", "0,02", "0,04", "0,1", "0,5", "1", "1,5"],
                )
                ax.set_xlim(0, 2.0)
            ax.grid(axis="x", alpha=0.2)
    fig.legend(
        *ax.get_legend_handles_labels(),
        loc="lower center",
        ncol=2,
        frameon=False,
    )
    save(fig, folder, "comparacion")


def support(folder, index):
    fig = figure(
        13,
        6.5,
        "Cobertura de las estimaciones",
        "Fracción de muestras válidas · el soporte común determina la puntuación",
    )
    for col, nominal in enumerate((50, 60)):
        ax = fig.add_axes([0.17 + col * 0.43, 0.20, 0.37, 0.58])
        y = np.arange(len(CASES))
        for k, (field, label) in enumerate(
            (
                ("coverage_plain", "PLL PI"),
                ("coverage_type3", "PLL tipo III"),
                ("coverage_shared", "Compartida"),
            ),
        ):
            x = [numeric(index[nominal, c][field]) for c in CASES]
            ax.plot(x, y + (k - 1) * 0.20, "o", color=COLORS[k], ms=5, label=label)
        ax.set_yticks(y, LABELS if col == 0 else [""] * len(y), fontsize=9)
        ax.set_ylim(len(y) - 0.5, -0.5)
        ax.set_xlim(-0.03, 1.03)
        ax.set_title(f"{nominal} Hz", color=INK)
        ax.set_xlabel("Cobertura")
        ax.grid(axis="x", alpha=0.2)
    fig.legend(
        *ax.get_legend_handles_labels(),
        loc="lower center",
        ncol=3,
        frameon=False,
    )
    save(fig, folder, "cobertura")


def dropout_support(folder, index):
    fig = figure(
        9,
        5,
        "Entrega durante la pérdida de señal",
        "Fracción de las 1.000 muestras del intervalo sin señal · nominales de 50 y 60 Hz",
    )
    ax = fig.add_axes([0.15, 0.20, 0.78, 0.60])
    x = np.arange(2)
    for i, (field, label) in enumerate(
        (("dropout_plain", "PLL PI"), ("dropout_type3", "PLL tipo III")),
    ):
        values = [numeric(index[n, "dropout"][field]) for n in (50, 60)]
        ax.bar(x + (i - 0.5) * 0.32, values, width=0.30, color=COLORS[i], label=label)
    ax.set_xticks(x, ["50 Hz", "60 Hz"])
    ax.set(ylabel="Fracción entregada", ylim=(0, 1.08))
    ax.grid(axis="y", alpha=0.2)
    ax.set_axisbelow(True)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=2, frameon=False)
    save(fig, folder, "entrega_sin_senal")


def dropout_example(folder, study):
    with np.load(study / "traces" / "60_dropout.npz", allow_pickle=False) as data:
        t, v, ref, plain, type3, vp, vt = (
            data[k].copy()
            for k in ("t", "v", "ref", "plain", "type3", "valid_plain", "valid_type3")
        )
    if t.ndim != 1 or any(a.shape != t.shape for a in (v, ref, plain, type3, vp, vt)):
        raise ValueError("Las trazas deben compartir el eje temporal")
    fig = figure(
        12,
        8,
        "Pérdida de señal y recuperación",
        "Ejemplo preseleccionado · nominal 60 Hz · evento entre 0,2 y 0,3 s",
    )
    ax = fig.add_axes([0.10, 0.60, 0.85, 0.23])
    zoom = (t >= 0.18) & (t <= 0.32)
    ax.plot(t[zoom], v[zoom], color=COLORS[1], lw=0.8)
    ax.set(xlabel="Tiempo (s)", ylabel="Tensión (p.u.)")
    ax = fig.add_axes([0.10, 0.31, 0.85, 0.22])
    ax.plot(t, ref, "k--", lw=1.2, label="Referencia")
    ax.plot(
        t,
        np.where(vp.astype(bool), plain, np.nan),
        color=COLORS[0],
        label="PLL PI",
    )
    ax.plot(
        t,
        np.where(vt.astype(bool), type3, np.nan),
        color=COLORS[1],
        label="PLL tipo III",
    )
    ax.set(xlabel="Tiempo (s)", ylabel="Frecuencia (Hz)")
    ax.legend(loc="best", ncol=3)
    ax = fig.add_axes([0.10, 0.10, 0.85, 0.12])
    ax.step(t, vp.astype(float), where="post", color=COLORS[0], label="PLL PI")
    ax.step(
        t,
        vt.astype(float),
        where="post",
        color=COLORS[1],
        ls="--",
        label="PLL tipo III",
    )
    ax.set_yticks([0, 1], ["Ausente", "Válida"])
    ax.set_xlabel("Tiempo (s)")
    for axis in fig.axes:
        axis.axvspan(0.2, 0.3, color="#e7edf2", alpha=0.5, zorder=-2)
        axis.grid(alpha=0.15)
    save(fig, folder, "recuperacion")


def render(study, output=None):
    index = load_summary(study)
    output = output or study / "figuras228"
    output.mkdir(parents=True, exist_ok=True)
    comparison(output, index)
    support(output, index)
    dropout_support(output, index)
    dropout_example(output, study)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    render(args.study, args.output)


if __name__ == "__main__":
    main()
