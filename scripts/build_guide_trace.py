"""Export the saved first-run voltage and estimates shown on the homepage."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from openfreqbench.io.trace_store import DirectoryTraceStore

SIGNAL = "81ea2e46296cbf55f50e7c212bc80e766d7eab8ca97144d91183b5324a1debce"


def export(study: Path) -> str:
    store = DirectoryTraceStore(study / "evidence")
    trials = tuple(store.read())
    trial, _ = trials
    rows = {}
    for item in trials:
        for pred in item.predictions:
            for score in pred.scores:
                if score.status != "ok" or score.rmse_hz is None:
                    raise ValueError("The demo requires complete scored pairs")
                rows.setdefault((score.key, pred.method_id), []).append(score.rmse_hz)
    if trial.signal_sha256 != SIGNAL:
        raise ValueError(
            "Reproduce the two-trial quickstart before exporting the chart",
        )
    case = trial.case
    if case.reference_hz is None or case.fs_hz != 10000 or case.event_s != 0.5:
        raise ValueError("Expected the reference and original IBR scenario")
    interval = slice(4600, 6001)
    shown = {"voltage": case.v_pu, "reference": case.reference_hz}
    for pred in trial.predictions:
        if not pred.valid[interval].all():
            raise ValueError("The selected time range contains invalid predictions")
        shown[pred.method_id] = pred.frequency_hz
    data = {
        "meanRmse": [
            [sum(rows[key, name]) / 2 for name in ("EKF_Freq", "ZeroCrossing")]
            for key in ("1cy", "100ms", "150-500ms")
        ],
        "seed": case.seed,
        "signal": trial.signal_sha256,
        "startMs": -40,
        "samplesPerMs": 10,
        "series": {k: v[interval].round(5).tolist() for k, v in shown.items()},
    }
    return (
        "window.ofbTrace = "
        + json.dumps(data, allow_nan=False, separators=(",", ":"))
        + ";\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    args = parser.parse_args()
    Path("docs/guide/assets/fault.js").write_text(
        export(args.study),
        encoding="utf-8",
        newline="\n",
    )
