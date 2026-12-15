"""Tuning protocols freeze search inputs before confirmatory evaluation."""

import pytest

from openfreqbench.tuning.protocol import TuningProtocol, p03_diagnostic_protocol


def _space():
    return {"alpha": tuple(range(27)), "beta": tuple(range(100))}


def _protocol():
    return TuningProtocol.freeze(
        tuning_seeds=[42],
        validation_seeds=[43],
        test_seeds=[44],
        search_space=_space(),
        objective="RMSE_HZ",
        budget=2700,
        fs_hz=10_000.0,
    )


def test_p03_diagnostic_declares_2700_configurations_and_is_not_confirmatory():
    protocol = p03_diagnostic_protocol(
        _space(),
        validation_seeds=[43],
        test_seeds=[44],
    )
    assert protocol.tuning_seeds == (42,)
    assert protocol.fs_hz == 10_000.0
    assert protocol.combinations == protocol.budget == 2700
    with pytest.raises(ValueError, match="cannot authorize confirmation"):
        protocol.confirm_space(_space())


def test_equivalent_protocols_have_identical_fingerprint():
    first = _protocol()
    second = TuningProtocol.freeze(
        tuning_seeds=(42,),
        validation_seeds=(43,),
        test_seeds=(44,),
        search_space={"beta": list(range(100)), "alpha": list(range(27))},
        objective="RMSE_HZ",
        budget=2700,
        fs_hz=10_000,
    )
    assert first.fingerprint == second.fingerprint
    assert first.confirm_space(_space()) == (44,)


def test_shared_seed_is_rejected_before_confirmation():
    with pytest.raises(ValueError, match="disjoint"):
        TuningProtocol.freeze(
            tuning_seeds=[42],
            validation_seeds=[43],
            test_seeds=[42],
            search_space=_space(),
            objective="RMSE_HZ",
            budget=2700,
            fs_hz=10_000.0,
        )


def test_mutated_search_space_cannot_be_confirmed():
    protocol = _protocol()
    changed = {**_space(), "gamma": [1]}
    with pytest.raises(ValueError, match="changed after protocol freeze"):
        protocol.confirm_space(changed)
