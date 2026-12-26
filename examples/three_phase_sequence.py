"""Compare one estimator on phase a and after the shared sequence front end.

    python examples/three_phase_sequence.py
    python examples/three_phase_sequence.py --method TFT --plot sequence.svg

Runs offline on one noise-free synthetic record with a sag in phases b and c.
The two rows use different channels, so the difference is not a ranking.
"""

from __future__ import annotations

import argparse
import math

import numpy as np

from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.experimental.sequence_frontend import PositiveSequenceFrontEnd
from openfreqbench.experimental.sequence_signals import (
    SequenceEvent,
    polar,
    sequence_of,
    synthesize,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--method", default="SRF_PLL")
    parser.add_argument("--nominal", type=int, choices=(50, 60), default=60)
    parser.add_argument("--plot", help="write the waveform and sequence figure here")
    args = parser.parse_args()

    phasors = polar(1, 0), polar(0.5, -105), polar(0.5, 105)
    content = sequence_of(*phasors)
    record = synthesize(
        SequenceEvent(content),
        nominal_hz=args.nominal,
        ramp_hz_s=-2,
        clearing_angle=math.radians(40),
    )
    front = PositiveSequenceFrontEnd(10_000, args.nominal)
    positive, _ = front.run(record.abc)
    for name, value in zip(("V0", "V1", "V2"), content, strict=True):
        print(f"{name} = {abs(value):.4f} pu peak")
    print(f"front-end group delay = {1e3 * front.group_delay_s:.3f} ms")

    cls = EstimatorRegistry.get(args.method)
    config = {"fs": 10_000.0}
    if "nominal_hz" in cls.default_config():
        config["nominal_hz"] = float(args.nominal)
    traces = {}
    for label, x in (("phase a", record.abc[:, 0]), ("front end", positive.real)):
        estimate = cls(config=config).run(x)
        traces[label] = estimate
        error = estimate - record.reference_hz
        fault = float(np.sqrt(np.mean(error[3000:6000] ** 2)))
        after = float(np.sqrt(np.mean(error[6000:] ** 2)))
        print(
            f"{args.method:12} {label:10} RMSE: fault {fault:.4f}, after {after:.4f} Hz",
        )

    if args.plot:
        from matplotlib.figure import Figure

        figure = Figure(figsize=(8, 7), layout="constrained")
        top, middle, bottom = figure.subplots(3, sharex=True)
        t = 1e3 * record.t
        for channel, name in enumerate("abc"):
            top.plot(t, record.abc[:, channel], label=f"phase {name}", lw=0.8)
        top.set_ylabel("Voltage (pu peak)")
        middle.plot(t, np.abs(positive), label="front end |V1|")
        middle.plot(t, np.abs(record.phasors), "--", label=["|V0|", "|V1|", "|V2|"])
        middle.set_ylabel("Sequence (pu peak)")
        for label, estimate in traces.items():
            bottom.plot(t, estimate, label=label)
        bottom.plot(t, record.reference_hz, "k--", label="positive-sequence reference")
        bottom.set(ylabel="Frequency (Hz)", xlabel="Time from onset (ms)")
        bottom.set_ylim(args.nominal - 6, args.nominal + 6)
        for axis in (top, middle, bottom):
            axis.legend(ncols=4, fontsize=8)
            axis.set_xlim(-40, 400)
        figure.savefig(args.plot)


if __name__ == "__main__":
    main()
