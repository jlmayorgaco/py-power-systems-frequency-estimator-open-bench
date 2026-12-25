"""Draw noise-free waveforms, sequence content and frequencies of study 226.

    python -m scripts.sequence226_plot --output docs/next/evidencia/sequence226
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

from matplotlib.figure import Figure
import numpy as np
from scripts import sequence226 as seq

from openfreqbench.experimental.sequence_frontend import PositiveSequenceFrontEnd

CASES = ("sag_a", "decay_0.6", "near_zero_v1")
COLORS = ("#0072B2", "#D55E00", "#009E73")


def draw(nominal: int) -> Figure:
    """Three registered cases at one nominal, constant carrier."""
    p = seq.load_protocol()
    angle = math.radians(p["deterministic_controls"]["clearing_angle_deg"])
    figure = Figure(figsize=(12, 8), layout="constrained")
    axes = figure.subplots(3, len(CASES), sharex=True, sharey="row")
    for column, case in enumerate(CASES):
        event = seq.event(p["cases"][case])
        record = seq.clean_record(p, event, nominal, "tone", angle)
        front, _ = PositiveSequenceFrontEnd(p["fs"], nominal).run(record.abc)
        found, _ = seq.tracks(p, record.abc, nominal, names=[])
        t = 1e3 * record.t
        wave, content, frequency = axes[:, column]
        for channel, color in enumerate(COLORS):
            x = record.abc[:, channel]
            wave.plot(t, x, color=color, lw=0.8, label=f"phase {'abc'[channel]}")
            size = np.abs(record.phasors[:, channel])
            content.plot(t, size, color=color, ls="--", label=f"|V{channel}| injected")
        content.plot(t, np.abs(front), color="black", lw=0.9, label="front end output")
        limit = p["reference"]["undefined_below_pu"]
        content.axhline(limit, color="gray", lw=0.6, ls=":", label="undefined below")
        own = record.phase_a_hz
        frequency.plot(t, own, color="gray", label="phase-a angle derivative")
        for track, color in (("phase_a", COLORS[0]), ("front_end", COLORS[1])):
            y, valid = found["hann3c", track]
            shown = np.where(valid, y, np.nan)
            frequency.plot(t, shown, color=color, lw=1, label=f"hann3c, {track}")
        ref = record.reference_hz
        frequency.plot(t, ref, color="black", ls="--", label="reference")
        wave.set_title(case)
        frequency.set_xlabel("Time from onset (ms)")
        frequency.set_ylim(nominal - 4, nominal + 4)
        frequency.set_xlim(-40, 440)
    for row, label in enumerate(
        ("Voltage (pu peak)", "Sequence (pu peak)", "Frequency (Hz)"),
    ):
        axes[row, 0].set_ylabel(label)
        handles, names = axes[row, 0].get_legend_handles_labels()
        axes[row, -1].legend(handles, names, fontsize=7, loc="upper right")
    figure.suptitle(f"Synthetic records, {nominal} Hz, no noise")
    return figure


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    for nominal in (50, 60):
        target = args.output / f"waveforms-{nominal}.png"
        draw(nominal).savefig(target, dpi=90, metadata={"Software": None})
        print(target)


if __name__ == "__main__":
    main()
