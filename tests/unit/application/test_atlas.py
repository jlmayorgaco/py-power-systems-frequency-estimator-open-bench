"""ATLAS sweeps preserve paired realization identity and test-seed provenance."""

from types import SimpleNamespace

import numpy as np
import pytest

from openfreqbench.application.atlas import (
    AtlasDesign,
    contrast_atlas,
    contrast_atlas_rows,
    run_atlas,
)
from openfreqbench.application.paired import BlockMethod, EventCase, Method
from openfreqbench.application.protocol import EvaluationProtocol
from openfreqbench.tuning.protocol import TuningProtocol


def _tuning_protocol(test_seeds=(10, 11, 12, 13)):
    return TuningProtocol.freeze(
        tuning_seeds=(1, 2),
        validation_seeds=(3,),
        test_seeds=test_seeds,
        search_space={"gain": (0.5, 1.0)},
        objective="RMSE_HZ",
        budget=2,
        fs_hz=1000.0,
    )


def _methods():
    class Scalar:
        def reset(self):
            self.index = 0

        def update(self, voltage, timestamp):
            self.index += 1
            return SimpleNamespace(frequency_hz=60.1, valid=True)

    def block(voltage, _fs, _nominal):
        return np.full(voltage.shape, 60.2), np.ones(voltage.shape, dtype=bool)

    return [Method("scalar", lambda *_: Scalar()), BlockMethod("block", "test", block)]


def test_three_magnitudes_two_signs_four_test_seeds_make_24_paired_cases():
    design = AtlasDesign.create(
        parameter="rocof",
        unit="Hz/s",
        magnitudes=(0.5, 1.0, 2.0),
        tuning_protocol=_tuning_protocol(),
    )

    def source(severity, seed):
        time_s = np.arange(1000) / 1000
        voltage = np.sin(2 * np.pi * 60 * time_s) + severity * 1e-3 + seed * 1e-5
        return EventCase(
            "atlas-fixture",
            seed,
            1000,
            60,
            0.1,
            time_s,
            voltage,
            np.full(time_s.shape, 60.0),
        )

    result = run_atlas(
        design,
        source,
        _methods(),
        protocol=EvaluationProtocol.event(60),
    )
    assert design.planned_cases == len(result.cases) == 24
    assert len(result.identities) == 48
    for item in result.cases:
        hashes = {
            identity.signal_sha256
            for identity in result.identities
            if identity.seed == item.trial.case.seed
            and identity.signed_severity == item.signed_severity
        }
        assert hashes == {item.trial.signal_sha256}
        assert [prediction.method_id for prediction in item.trial.predictions] == [
            "scalar",
            "block",
        ]
    contrasts = contrast_atlas(result, ("scalar", "block"), n_resamples=20)
    assert len(contrasts) == 18
    assert all(item["planned"] == item["eligible"] == 4 for item in contrasts.values())


def test_shared_tuning_seed_is_rejected_before_cases_are_run():
    with pytest.raises(ValueError, match="disjoint"):
        _tuning_protocol(test_seeds=(1, 11, 12, 13))


def test_signal_hash_mismatch_is_excluded_from_paired_contrast():
    rows = [
        {
            "seed": 10,
            "key": "point:window",
            "method": "scalar",
            "scenario": "same-point",
            "signal_sha256": "signal-a",
            "status": "ok",
            "rmse_hz": 0.1,
        },
        {
            "seed": 10,
            "key": "point:window",
            "method": "block",
            "scenario": "same-point",
            "signal_sha256": "signal-b",
            "status": "ok",
            "rmse_hz": 0.2,
        },
    ]
    contrast = contrast_atlas_rows(rows, (10,), ("scalar", "block"))
    assert contrast["point:window"]["eligible"] == 0
    assert contrast["point:window"]["excluded"] == {"identity_mismatch": 1}


def test_contrast_rejects_non_test_seed():
    with pytest.raises(ValueError, match="outside the reserved test set"):
        contrast_atlas_rows(
            [{"seed": 99, "key": "window", "method": "scalar"}],
            (10, 11),
            ("scalar", "block"),
        )
