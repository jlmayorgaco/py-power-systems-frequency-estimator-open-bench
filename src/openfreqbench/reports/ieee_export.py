"""Manuscript assets and a paginated study report. No claims of certification."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

from matplotlib import rc_context
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure

from openfreqbench.io.trace_store import write_json
from openfreqbench.reports.report_model import ReportModel


def _tex(value: str) -> str:
    symbols = {
        "\\": r"\textbackslash{}",
        "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
    }
    return "".join(
        symbols.get(c, "\\" + c if c in "&%$#_{}" else " " if c.isspace() else c)
        for c in value
    )


def export_ieee(
    model: ReportModel,
    directory: Path,
    *,
    width_mm: float = 88.9,
    digits: int = 6,
) -> None:
    """Create vector PDF/SVG figures, LaTeX tables and a provenance record."""
    if not 60 <= width_mm <= 220 or type(digits) is not int or not 1 <= digits <= 12:
        raise ValueError("Expected width 60-220 mm and 1-12 significant digits")
    directory.mkdir(exist_ok=False)
    write_json(
        directory / "sources.json",
        {
            "experiment": model.experiment_id,
            "scenario": model.scenario,
            "plan_sha256": model.plan_sha256,
            "seeds": list(model.seeds),
            "configuration": model.configuration,
            "width_mm": width_mm,
            "digits": digits,
            "figures": {
                f"figure-{i:02d}": item.caption
                for i, item in enumerate(model.figures, 1)
            },
            "metrics": [asdict(row) for row in model.rows],
        },
    )
    lines = []
    with (
        rc_context({"pdf.fonttype": 42, "svg.fonttype": "none", "text.usetex": False}),
        PdfPages(
            directory / "report.pdf",
            metadata={"Title": model.experiment_id, "Subject": model.plan_sha256},
        ) as pdf,
    ):
        for row in model.rows:
            value = "--" if row.rmse_hz is None else f"{row.rmse_hz:.{digits}g}"
            lines.append(
                (
                    str(row.seed),
                    row.method,
                    row.window,
                    value,
                    f"{row.valid}/{row.expected}",
                    row.status,
                ),
            )
        for start in range(0, max(1, len(lines)), 32):
            page = Figure(figsize=(8.27, 11.69))
            page.text(
                0.07,
                0.94,
                model.experiment_id,
                fontsize=17,
                weight="bold",
                parse_math=False,
            )
            page.text(
                0.07,
                0.9,
                f"{model.scenario}    |    {len(model.seeds)} trials    |    Window scores",
                parse_math=False,
            )
            page.text(0.07, 0.87, f"Plan SHA-256    {model.plan_sha256}", fontsize=7)
            page.text(
                0.07,
                0.84,
                "Seed         Method           Window         RMSE (Hz)    Coverage     Status",
                family="monospace",
                fontsize=9,
            )
            for i, fields in enumerate(lines[start : start + 32]):
                text = "".join(
                    f"{value:<{width}}"
                    for value, width in zip(
                        fields,
                        (13, 17, 15, 13, 13, 12),
                        strict=True,
                    )
                )
                page.text(
                    0.07,
                    0.81 - i * 0.022,
                    text,
                    fontsize=9,
                    family="monospace",
                    parse_math=False,
                )
            if not lines:
                page.text(0.07, 0.78, "Scores unavailable")
            page.text(
                0.07,
                0.055,
                "Coverage shows valid / expected samples. Missing RMSE is marked --.",
                fontsize=8,
            )
            pdf.savefig(page)
        for i, item in enumerate(model.figures, 1):
            pdf.savefig(item.figure)
            # Scale the vector viewport uniformly, keeping labels in their designed positions.
            from io import BytesIO
            from xml.etree import ElementTree as ET

            buf = BytesIO()
            item.figure.savefig(buf, format="svg", metadata={"Date": None})
            root = ET.fromstring(buf.getvalue())
            _, _, w, h = map(float, root.attrib["viewBox"].split())
            root.set("width", f"{width_mm:g}mm")
            root.set("height", f"{width_mm*h/w:g}mm")
            ET.ElementTree(root).write(
                directory / f"figure-{i:02d}.svg",
                encoding="utf-8",
                xml_declaration=True,
            )
    with (directory / "scores.tex").open("x", encoding="utf-8") as stream:
        for start in range(0, max(1, len(lines)), 24):
            stream.write(r"\begin{tabular}{rllrrl}" + "\n")
            stream.write(
                r"Seed & Method & Window & RMSE (Hz) & Valid/expected & Status \\"
                + "\n"
                + r"\hline"
                + "\n",
            )
            for fields in lines[start : start + 24]:
                stream.write(" & ".join(map(_tex, fields)) + r" \\" + "\n")
            stream.write(r"\end{tabular}" + "\n\n")
