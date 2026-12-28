"""Publication-ready single-event plotting bundles."""

from __future__ import annotations

import csv
import hashlib
import json
import math
from pathlib import Path
import shutil
from typing import Any

from openfreqbench._version import __version__

_COLUMNS = ("time_s", "voltage_pu", "reference_hz", "estimate_hz")


def _read_source(
    path: Path,
    case: str | None,
    method: str | None,
) -> tuple[list[dict[str, Any]], bytes]:
    try:
        raw = path.read_bytes()
        text = raw.decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(f"Cannot read UTF-8 source CSV: {path}") from exc
    try:
        if case is not None and method is not None:
            from openfreqbench.plotting.panel_input import select_panel_trace

            text = select_panel_trace(text, case, method)
        reader = csv.DictReader(text.splitlines(), strict=True)
        if tuple(reader.fieldnames or ()) != _COLUMNS:
            raise ValueError(
                "CSV header must be time_s,voltage_pu,reference_hz,estimate_hz",
            )
        rows: list[dict[str, Any]] = []
        previous: float | None = None
        for line, row in enumerate(reader, start=2):
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"CSV row {line} has the wrong number of columns")
            parsed: dict[str, Any] = {}
            for name in _COLUMNS:
                value = (row[name] or "").strip()
                if not value:
                    if name == "time_s":
                        raise ValueError(f"CSV row {line}: time_s cannot be blank")
                    parsed[name] = None
                    continue
                try:
                    number = float(value)
                except ValueError as exc:
                    raise ValueError(
                        f"CSV row {line}: {name} must be numeric or blank",
                    ) from exc
                if not math.isfinite(number):
                    raise ValueError(f"CSV row {line}: {name} must be finite")
                parsed[name] = number
            error = None
            if parsed["reference_hz"] is not None and parsed["estimate_hz"] is not None:
                error = (parsed["estimate_hz"] - parsed["reference_hz"]) * 1000.0
                if not math.isfinite(error):
                    raise ValueError(
                        f"CSV row {line}: signed error outside finite range",
                    )
            parsed["error_mhz"] = error
            t = parsed["time_s"]
            if previous is not None and t <= previous:
                raise ValueError("time_s must be strictly increasing")
            previous = t
            parsed["_raw"] = {name: row[name] for name in _COLUMNS}
            rows.append(parsed)
    except csv.Error as exc:
        raise ValueError("Malformed CSV source") from exc
    if not rows:
        raise ValueError("CSV must contain at least one data row")
    return rows, raw


def _draw_bundle(
    rows: list[dict[str, Any]],
    output: Path,
    event_s: float,
    zoom_ms: float,
    label: str,
) -> tuple[float, float]:
    """Draw each column from its own sample support, without resampling."""
    import matplotlib as mpl
    from matplotlib.figure import Figure
    from matplotlib.ticker import FuncFormatter, MaxNLocator
    import numpy as np

    t, voltage, ref, est = (
        np.array([row[name] for row in rows], dtype=float) for name in _COLUMNS
    )
    err = np.array([row["error_mhz"] for row in rows], dtype=float)
    half = zoom_ms / 2000.0
    zoom = (max(float(t[0]), event_s - half), min(float(t[-1]), event_s + half))
    limits = ((float(t[0]), float(t[-1])), zoom)
    if event_s - half >= event_s + half:
        raise ValueError("Zoom is too small for the time resolution")
    with mpl.rc_context(
        {
            "svg.hashsalt": "openfreqbench-event-bundle",
            "svg.fonttype": "none",
            "pdf.fonttype": 42,
            "font.family": "DejaVu Sans",
            "font.size": 8,
            "path.simplify": False,
            "axes.unicode_minus": True,
        },
    ):
        figure = Figure(figsize=(7.16, 5.25))
        axes = figure.subplots(3, 2, sharex="col", squeeze=False)
        figure.subplots_adjust(
            left=0.112,
            bottom=0.102,
            right=0.975,
            top=0.842,
            wspace=0.30,
            hspace=0.24,
        )
        traces = (
            (0, voltage, "#096b9b", "Voltage", "-"),
            (1, est, "#c84317", "Estimate", "-"),
            (1, ref, "#192f47", "Reference", "--"),
            (2, err, "#007865", "Signed error", "-"),
        )
        for col, (left, right) in enumerate(limits):
            selected = (t >= left) & (t <= right)
            x = t[selected]
            for index, full, color, name, style in traces:
                y = full[selected]
                axis = axes[index, col]
                axis.plot(x, y, color=color, lw=0.95, label=name, ls=style)
                # Preserve isolated samples. Marking every sample obscures gaps
                # in long 10 kHz records and creates very large vector files.
                ok = np.isfinite(y)
                if ok.any():
                    lone = ok & ~np.r_[False, ok[:-1]] & ~np.r_[ok[1:], False]
                    if lone.any():
                        axis.plot(x[lone], y[lone], "o", color=color, ms=3)
            for row in range(3):
                ax = axes[row, col]
                ax.set_axisbelow(True)
                ax.grid(axis="y", color="#d5dee5", lw=0.5)
                ax.spines[["top", "right"]].set_visible(False)
                ax.spines[["left", "bottom"]].set_color("#647480")
                if not any(np.isfinite(line.get_ydata()).any() for line in ax.lines):
                    ax.text(
                        0.5,
                        0.72,
                        "No valid samples",
                        ha="center",
                        transform=ax.transAxes,
                        bbox={"fc": "white", "ec": "none"},
                    )
                ax.axvline(event_s, color="#73408c", ls=":", lw=1.25, label="Event")
                ax.set_xlim(
                    (left, right) if left < right else (event_s - half, event_s + half),
                )
                ax.tick_params(labelsize=7)
                ax.margins(y=0.09)
                ax.ticklabel_format(style="plain", useOffset=False, axis="y")
                ax.xaxis.set_major_locator(MaxNLocator(nbins=5))
                ax.yaxis.set_major_locator(MaxNLocator(nbins=4))
            axes[2, col].axhline(0, color="#738694", lw=0.65, ls="--", zorder=1)
            if col:
                axes[2, col].xaxis.set_major_formatter(
                    FuncFormatter(lambda val, _: f"{(val - event_s) * 1000:.5g}"),
                )
                axes[2, col].set_xlabel("Time from event (ms)")
            else:
                axes[2, col].set_xlabel("Time (s)")
            detail = (
                f"Event detail  /  {(right-left)*1000:g} ms"
                if right > left
                else "Single sample"
            )
            title = label if col == 0 else detail
            axes[0, col].set_title(title, loc="left", fontsize=9, weight="bold", pad=7)
        for ax, unit in zip(
            axes[:, 0],
            ("Voltage (pu)", "Frequency (Hz)", "Error (mHz)"),
            strict=True,
        ):
            ax.set_ylabel(unit)
        figure.align_ylabels(axes[:, 0])
        handles = [
            next(line for line in axes[i, 0].lines if line.get_label() == name)
            for i, _, _, name, _ in traces
        ]
        handles.append(axes[0, 0].lines[-1])
        figure.legend(
            handles=handles,
            loc="upper center",
            bbox_to_anchor=(0.50, 0.991),
            ncol=5,
            frameon=False,
            fontsize=8,
            handlelength=2.4,
        )
        title = "OpenFreqBench event trace"
        figure.savefig(
            output / "event_bundle.svg",
            format="svg",
            metadata={"Title": title, "Date": None},
        )
        figure.savefig(
            output / "event_bundle.pdf",
            format="pdf",
            metadata={"Title": title, "CreationDate": None, "ModDate": None},
        )
        figure.clear()
    return zoom


def export_event_bundle(
    source: Path,
    output: Path,
    *,
    event_s: float,
    zoom_ms: float = 30.0,
    case: str | None = None,
    method: str | None = None,
) -> Path:
    """Export vector event plots, exact source values, caption, and provenance manifest.

    Blank signal fields remain missing and break plotted lines. Time samples are never
    resampled or interpolated; signed errors exist only where both frequency inputs exist.
    """
    source, output = Path(source), Path(output)
    if not math.isfinite(event_s):
        raise ValueError("event_s must be finite")
    if not math.isfinite(zoom_ms) or zoom_ms <= 0:
        raise ValueError("zoom_ms must be finite and positive")
    if (case is None) != (method is None):
        raise ValueError("Specify both case and method for a panel trace")
    if case is not None and event_s != 0:
        raise ValueError("Panel traces use the event at 0 s")
    rows, source_bytes = _read_source(source, case, method)
    if not rows[0]["time_s"] <= event_s <= rows[-1]["time_s"]:
        raise ValueError("event_s must fall within the source record")
    if output.exists():
        raise FileExistsError(f"Output already exists: {output}")
    output.mkdir(parents=True, exist_ok=False)
    try:
        label = f"{case}  /  {method}  /  block 0" if case else "Full trace"
        left, right = _draw_bundle(rows, output, event_s, zoom_ms, label)
        table_path = output / "source_values.csv"
        with table_path.open("x", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow((*_COLUMNS, "error_mhz"))
            for row in rows:
                vals = [row["_raw"][name] for name in _COLUMNS]
                error = row["error_mhz"]
                writer.writerow((*vals, "" if error is None else format(error, ".17g")))
        caption = (
            "Voltage, reference and estimated frequency, and signed estimation error "
            f"(estimate minus reference) around the event at {event_s:g} s. The left column "
            f"shows the full trace. The right column covers {left:.12g} to {right:.12g} s "
            f"({zoom_ms:g} ms requested, limited to the available record). "
            "The vertical scales are independent. A blank value marks a gap. "
            "No interpolation is applied to missing samples."
        )
        if case is not None:
            caption = f"Paired panel {case}, block 0, {method}. " + caption
        (output / "caption.txt").write_text(caption + "\n", encoding="utf-8")
        hashes = {
            name: hashlib.sha256((output / name).read_bytes()).hexdigest()
            for name in (
                "event_bundle.svg",
                "event_bundle.pdf",
                "source_values.csv",
                "caption.txt",
            )
        }
        gap_counts = {
            name: sum(row[name] is None for row in rows)
            for name in (*_COLUMNS[1:], "error_mhz")
        }
        manifest = {
            "schema": "event-figure-v1",
            "zoom_bounds_s": [left, right],
            "source_sha256": hashlib.sha256(source_bytes).hexdigest(),
            "openfreqbench_version": __version__,
            "event_s": event_s,
            "zoom_ms": zoom_ms,
            "units": {
                "time_s": "s",
                "voltage_pu": "p.u.",
                "reference_hz": "Hz",
                "estimate_hz": "Hz",
                "error_mhz": "mHz",
            },
            "rows": len(rows),
            "gap_counts": gap_counts,
            "files_sha256": hashes,
        }
        if case is not None:
            manifest["panel"] = {"case": case, "block": 0, "method": method}
        (output / "manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except Exception:
        shutil.rmtree(output)
        raise
    return output
