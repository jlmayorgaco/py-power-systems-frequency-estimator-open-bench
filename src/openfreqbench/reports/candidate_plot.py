"""Small, deterministic SVG diagnostics for frequency estimator traces."""

from __future__ import annotations

from html import escape
import math
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from numpy.typing import NDArray

_W, _H = 1000, 805
_NAVY, _TEAL, _ORANGE = "#102e50", "#006d80", "#be480e"
_GRID = "#dce4ea"
_RATE = 10_000.0
_PLOT_LIMIT = 1.0e6


def _finite(values: Any) -> list[float]:
    """Return finite numeric values from an array-like input."""
    try:
        return [float(v) for v in values if math.isfinite(float(v))]
    except (TypeError, ValueError):
        return []


def _path(
    values: Any,
    start: int,
    stop: int,
    x0: float,
    y0: float,
    width: float,
    height: float,
    ymin: float,
    ymax: float,
    limit: int = 900,
) -> str:
    """Build a decimated polyline, retaining each pixel bucket's extrema."""
    seq = values
    n = len(seq)
    start, stop = max(0, start), min(n, stop)
    if stop <= start:
        return ""
    span = stop - start
    buckets: dict[int, list[int]] = {}
    indices: list[int]
    if span <= limit:
        indices = list(range(start, stop))
    else:
        # Keep chronological minima and maxima for every horizontal bucket.
        for i in range(start, stop):
            try:
                v = float(seq[i])
            except (TypeError, ValueError):
                continue
            if not math.isfinite(v):
                continue
            b = min(limit - 1, (i - start) * limit // span)
            buckets.setdefault(b, []).append(i)
        chosen: list[int] = []
        for ids in buckets.values():
            lo = min(ids, key=lambda i: float(seq[i]))
            hi = max(ids, key=lambda i: float(seq[i]))
            chosen.extend(sorted({ids[0], lo, hi, ids[-1]}))
        indices = sorted(set(chosen))
    commands: list[str] = []
    pen = False
    last_i: int | None = None
    for i in indices:
        try:
            v = float(seq[i])
        except (TypeError, ValueError):
            v = math.nan
        if not math.isfinite(v):
            pen = False
            last_i = i
            continue
        if last_i is not None and i > last_i + 1:
            # Never bridge missing runs that were omitted by decimation.
            try:
                gap = any(
                    not math.isfinite(float(seq[k])) for k in range(last_i + 1, i)
                )
            except (TypeError, ValueError):
                gap = True
            if gap:
                pen = False
        x = x0 + (i - start) * width / max(1, span - 1)
        v = max(-_PLOT_LIMIT, min(_PLOT_LIMIT, v))
        y = y0 + height * (ymax - v) / max(1e-12, ymax - ymin)
        commands.append(("L" if pen else "M") + f"{x:.2f},{y:.2f}")
        pen = True
        last_i = i
    return " ".join(commands)


def _bounds(series: list[Any], default: tuple[float, float]) -> tuple[float, float]:
    vals = [max(-_PLOT_LIMIT, min(_PLOT_LIMIT, v)) for s in series for v in _finite(s)]
    if not vals:
        return default
    lo, hi = min(vals), max(vals)
    pad = max(abs(lo) * 0.02, 0.5) if lo == hi else (hi - lo) * 0.08
    return lo - pad, hi + pad


def render_trace(
    title: str,
    voltage: NDArray[Any],
    reference: NDArray[Any],
    predictions: NDArray[Any],
    event: int | None,
) -> str:
    """Render a self-contained four-panel SVG from 10 kHz trace arrays.

    ``predictions[0]`` is the candidate; subsequent rows are baselines.
    Non-finite estimates are drawn as gaps. The returned SVG has no external
    assets, scripts, locale-sensitive formatting, or plotting dependencies.
    """
    try:
        rows = [predictions[i] for i in range(len(predictions))]
    except (TypeError, IndexError):
        rows = []
    if not rows:
        rows = [[]]
    n = max([len(voltage), len(reference), *(len(r) for r in rows)], default=0)
    n = max(1, n)
    ref = reference
    candidate = rows[0]
    baselines = rows[1:]
    t_event = event / _RATE if event is not None and event >= 0 else None
    if t_event is None:
        center = min(0.5, max(0.0, (n - 1) / _RATE))
        zoom_label = "Zoom at scoring start · source time (s)"
    else:
        center = t_event
        zoom_label = "Event detail · time from event (ms)"

    # Layout coordinates leave room for labels and keep panels visually distinct.
    left, right = 92.0, 966.0
    plotw = right - left
    panels = [(130.0, 250.0), (350.0, 470.0), (570.0, 690.0)]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_W} {_H}" role="img">',
        f"<title>{escape(str(title))}</title>",
        "<desc>Frequency trace overview, voltage waveform, event detail, and estimator availability. Candidate and reference are compared with baseline estimates; missing estimates remain visible as gaps. Extreme values beyond plus or minus one million are clipped in plotted coordinates.</desc>",
        '<rect width="1000" height="805" fill="#ffffff"/>',
        f'<text x="92" y="42" fill="{_NAVY}" font-family="Arial,sans-serif" font-size="23" font-weight="700">{escape(str(title))}</text>',
    ]

    def axes(
        y0: float,
        y1: float,
        ymin: float,
        ymax: float,
        ylabel: str,
        ticks: list[float],
        xlabels: list[tuple[float, str]],
        xlab: str,
    ) -> None:
        step = abs(ymax - ymin) / 4
        decimals = min(6, max(2, 1 - math.floor(math.log10(step)))) if step > 0 else 2
        for val in ticks:
            label = (
                f"{round(val,decimals) or 0.0:.{decimals}f}"
                if abs(val) < 10000
                else f"{val:.1e}"
            )
            y = y1 - (val - ymin) / (ymax - ymin) * (y1 - y0)
            parts.append(
                f'<line x1="{left:.0f}" y1="{y:.1f}" x2="{right:.0f}" y2="{y:.1f}" stroke="{_GRID}" stroke-width="1"/>',
            )
            parts.append(
                f'<text x="{left - 12:.0f}" y="{y + 4:.1f}" text-anchor="end" fill="{_NAVY}" font-family="Arial,sans-serif" font-size="12">{label}</text>',
            )
        parts.append(
            f'<line x1="{left:.0f}" y1="{y0:.0f}" x2="{left:.0f}" y2="{y1:.0f}" stroke="{_NAVY}"/>',
        )
        parts.append(
            f'<line x1="{left:.0f}" y1="{y1:.0f}" x2="{right:.0f}" y2="{y1:.0f}" stroke="{_NAVY}"/>',
        )
        parts.append(
            f'<text transform="translate(23 {(y0 + y1) / 2:.0f}) rotate(-90)" text-anchor="middle" fill="{_NAVY}" font-family="Arial,sans-serif" font-size="13">{escape(ylabel)}</text>',
        )
        for x, lab in xlabels:
            parts.append(
                f'<line x1="{x:.1f}" y1="{y1:.0f}" x2="{x:.1f}" y2="{y1 + 4:.0f}" stroke="{_NAVY}"/>',
            )
            parts.append(
                f'<text x="{x:.1f}" y="{y1 + 19:.0f}" text-anchor="middle" fill="{_NAVY}" font-family="Arial,sans-serif" font-size="12">{escape(lab)}</text>',
            )
        parts.append(
            f'<text x="{(left + right) / 2:.0f}" y="{y1 + 39:.0f}" text-anchor="middle" fill="{_NAVY}" font-family="Arial,sans-serif" font-size="13">{escape(xlab)}</text>',
        )

    fseries = [ref, candidate]
    fy0, fy1 = _bounds(fseries, (49.0, 51.0))
    overview_ticks = [fy0 + (fy1 - fy0) * k / 4 for k in range(5)]
    axes(
        *panels[0],
        fy0,
        fy1,
        "Frequency (Hz)",
        overview_ticks,
        [(left + plotw * k / 4, f"{n * k / 4 / _RATE:.2f}") for k in range(5)],
        "Source time (s)",
    )
    d = _path(ref, 0, n, left, panels[0][0], plotw, 120, fy0, fy1, 850)
    if d:
        parts.append(
            f'<path d="{d}" fill="none" stroke="{_ORANGE}" stroke-width="2" stroke-dasharray="7 5"/>',
        )
    d = _path(candidate, 0, n, left, panels[0][0], plotw, 120, fy0, fy1, 850)
    if d:
        parts.append(f'<path d="{d}" fill="none" stroke="{_TEAL}" stroke-width="2.4"/>')
    if event is not None and event >= 0 and n:
        x = left + event / max(1, n - 1) * plotw
        parts.append(
            f'<line x1="{x:.2f}" y1="130" x2="{x:.2f}" y2="250" stroke="{_NAVY}" stroke-dasharray="3 4"/>',
        )

    # Voltage detail spans the same ±40/+120 ms interval as frequency zoom.
    vstart, vstop = max(0, int((center - 0.04) * _RATE)), min(
        n,
        int((center + 0.12) * _RATE) + 1,
    )
    vals = (
        _finite(voltage[vstart:vstop])
        if len(voltage) >= vstop
        else _finite(voltage[vstart:])
    )
    vlo, vhi = _bounds([vals], (0.9, 1.1))
    axes(
        *panels[1],
        vlo,
        vhi,
        "Voltage (pu)",
        [vlo + (vhi - vlo) * k / 4 for k in range(5)],
        [
            (left + plotw * k / 4, f"{(vstart + (vstop - vstart) * k / 4) / _RATE:.3f}")
            for k in range(5)
        ],
        "Source time (s)",
    )
    if len(voltage):
        dv = _path(
            voltage,
            vstart,
            min(vstop, len(voltage)),
            left,
            panels[1][0],
            plotw,
            120,
            vlo,
            vhi,
            850,
        )
        if dv:
            parts.append(
                f'<path d="{dv}" fill="none" stroke="{_NAVY}" stroke-width="1.6"/>',
            )
    if event is not None and event >= 0:
        x = left + ((event - vstart) / max(1, vstop - vstart - 1)) * plotw
        parts.append(
            f'<line x1="{x:.2f}" y1="350" x2="{x:.2f}" y2="470" stroke="{_ORANGE}" stroke-dasharray="4 4"/>',
        )

    zstart, zstop = max(0, int((center - 0.04) * _RATE)), min(
        n,
        int((center + 0.12) * _RATE) + 1,
    )
    zlo, zhi = _bounds(
        [
            ref[zstart:zstop],
            candidate[zstart:zstop],
        ],
        (49, 51),
    )
    axes(
        *panels[2],
        zlo,
        zhi,
        "Frequency (Hz)",
        [zlo + (zhi - zlo) * k / 4 for k in range(5)],
        [
            (
                left + plotw * k / 4,
                (
                    f"{-40 + 160 * k / 4:.0f}"
                    if t_event is not None
                    else f"{zstart / _RATE + 0.16 * k / 4:.3f}"
                ),
            )
            for k in range(5)
        ],
        zoom_label,
    )
    for seq, color, sw, dash in ((ref, _ORANGE, 2, "7 5"), (candidate, _TEAL, 2.4, "")):
        d = _path(seq, zstart, zstop, left, panels[2][0], plotw, 120, zlo, zhi, 850)
        if d:
            parts.append(
                f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}"'
                + (f' stroke-dasharray="{dash}"' if dash else "")
                + "/>",
            )
    if event is not None and event >= 0:
        x = left + (event - zstart) / max(1, zstop - zstart - 1) * plotw
        parts.append(
            f'<line x1="{x:.2f}" y1="570" x2="{x:.2f}" y2="690" stroke="{_NAVY}" stroke-dasharray="3 4"/>',
        )

    # Per-bin availability plus the intersection makes marginal and shared
    # support explicit, including isolated missing runs.
    ay = 746
    parts.append(
        f'<text x="92" y="{ay}" fill="{_NAVY}" font-family="Arial,sans-serif" font-size="13" font-weight="700">Estimate availability across the full record (darker bins indicate more coverage)</text>',
    )
    all_series = [candidate, *baselines]

    def availability_row(name: str, seqs: list[Any], y: float, color: str) -> None:
        parts.append(
            f'<text x="92" y="{y + 8:.1f}" fill="{_NAVY}" font-family="Arial,sans-serif" font-size="10">{name}</text>',
        )
        bx, bw, bins = 180.0, 780.0, 80
        for b in range(bins):
            a, z = int(n * b / bins), max(
                int(n * b / bins) + 1,
                int(n * (b + 1) / bins),
            )
            available = sum(
                1
                for k in range(a, min(z, n))
                if all(k < len(q) and math.isfinite(float(q[k])) for q in seqs)
            )
            coverage = available / max(1, z - a)
            if coverage > 0:
                parts.append(
                    f'<rect x="{bx + b * bw / bins:.1f}" y="{y:.1f}" width="{bw / bins + 0.2:.1f}" height="5" fill="{color}" opacity="{coverage:.3f}"/>',
                )
        parts.append(
            f'<line x1="{bx:.0f}" y1="{y + 6:.1f}" x2="{bx + bw:.0f}" y2="{y + 6:.1f}" stroke="{_GRID}" stroke-width="0.6"/>',
        )

    availability_row("Candidate", [candidate], ay + 15, _TEAL)
    availability_row(
        "Common support",
        [reference, *all_series],
        ay + 25,
        _NAVY,
    )
    # Legend in the open strip above the first panel.
    legend_y = 83
    for x, color, label, dashed in (
        (92, _TEAL, "Candidate", False),
        (270, _ORANGE, "Reference", True),
    ):
        parts.append(
            f'<line x1="{x}" y1="{legend_y}" x2="{x + 28}" y2="{legend_y}" stroke="{color}" stroke-width="2.4"'
            + (' stroke-dasharray="6 4"' if dashed else "")
            + "/>",
        )
        parts.append(
            f'<text x="{x + 36}" y="{legend_y + 4}" fill="{_NAVY}" font-family="Arial,sans-serif" font-size="12">{label}</text>',
        )
    parts.append("</svg>")
    return "\n".join(parts)
