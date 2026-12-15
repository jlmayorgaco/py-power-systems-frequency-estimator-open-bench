"""Portable, long-format rows for the paired CLI and Python examples."""

from collections.abc import Iterator
from dataclasses import asdict
from typing import Any

from openfreqbench.application.paired import PairedTrial


def score_rows(trial: PairedTrial) -> Iterator[dict[str, Any]]:
    for prediction in trial.predictions:
        for score in prediction.scores:
            yield {
                "scenario": trial.case.scenario_id,
                "seed": trial.case.seed,
                "signal_sha256": trial.signal_sha256,
                "method": prediction.method_id,
                "backend": prediction.backend,
                **asdict(score),
            }
