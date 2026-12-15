"""The block adapter receives only public inputs and cannot taint another method."""

import numpy as np
import pytest

from openfreqbench.application.paired import BlockMethod, EventCase, run_paired
from openfreqbench.runners.paired import registered_method, run_registered_pairs
from openfreqbench.scenarios.g4.ibr_fault_v1 import IbrFaultV1


def source(seed):
    t = np.arange(800) / 1000
    return EventCase(
        "control",
        seed,
        1000,
        60,
        0.1,
        t,
        np.sin(120 * np.pi * t),
        t * 0 + 60,
    )


def test_block_and_scalar_share_inputs_and_scoring_with_isolated_memory():
    reference = source(1)
    leaked = []

    def compute(v, fs, f0):
        assert (fs, f0) == (1000, 60)
        np.testing.assert_array_equal(v, reference.v_pu)
        v.fill(61)
        v[100] = np.nan
        mask = np.ones(len(v), dtype=bool)
        mask[133] = False
        leaked.extend((v, mask))
        return v, mask

    trial = next(
        run_paired(
            source,
            [
                BlockMethod("test", "example", compute),
                registered_method("ZeroCrossing"),
            ],
            [1],
        ),
    )
    first, second = trial.predictions
    leaked[0].fill(0)
    leaked[1].fill(False)
    np.testing.assert_array_equal(trial.case.v_pu, reference.v_pu)
    assert trial.signal_sha256 == reference.signal_sha256()
    assert (first.backend, second.backend) == ("example", "python-sample")
    assert not first.frequency_hz.flags.writeable and not first.valid.flags.writeable
    assert np.isnan(first.frequency_hz[100]) and not first.valid[100]
    assert [s.valid for s in first.scores] == [16, 98, 350]
    assert [s.rmse_hz for s in first.scores] == [None, None, 1]
    assert all(s.status == "ok" for s in second.scores)


@pytest.mark.parametrize(
    ("shape", "count", "dtype"),
    [
        ((800, 1), 800, bool),
        ((799,), 799, bool),
        ((800,), 799, bool),
        ((800,), 800, int),
    ],
)
def test_wrong_shapes_and_non_boolean_masks_are_rejected(shape, count, dtype):
    wrong = BlockMethod(
        "bad",
        "test",
        lambda *_: (np.ones(shape), np.ones(count, dtype=dtype)),
    )
    with pytest.raises(ValueError, match="boolean"):
        next(run_paired(source, [wrong, registered_method("ZeroCrossing")], [1]))


def test_factory_cannot_substitute_a_different_method():
    with pytest.raises(ValueError, match="ID"):
        run_registered_pairs(
            IbrFaultV1(),
            ["ZeroCrossing", "EKF_Freq"],
            master_seed=1,
            n_runs=1,
            method_factory=lambda _: registered_method("ZeroCrossing"),
        )
