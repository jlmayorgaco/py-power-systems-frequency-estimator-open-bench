"""Versioned Type-3 candidate, fault semantics, and common-support reductions."""

import numpy as np
import pytest
from scripts.compare228 import EVENT, RESTORE, score, signal, summarize

from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.experimental import ExperimentalRegistry, Type3SOGIPLL


def test_versioned_candidate_and_one_step_fixture():
    assert len(EstimatorRegistry.list_names()) == 40
    assert set(ExperimentalRegistry.list_names()) - set(
        EstimatorRegistry.list_names(),
    ) == {"Type3_SOGI_PLL_v1"}
    model = ExperimentalRegistry.build("Type3_SOGI_PLL_v1")
    first = model.update(0.3)
    assert first.frequency_hz == pytest.approx(70.0)
    assert first.amplitude_pu == pytest.approx(0.0077882295308068054, abs=1e-14)
    assert model._a == pytest.approx(0.007786846297998659, abs=1e-14)
    assert model._b == pytest.approx(-0.00014677859474655278, abs=1e-14)
    assert model._i1 == model._i2 == 0 and not first.valid
    model.reset()
    assert model.update(1e-10).frequency_hz == pytest.approx(
        60.0310603987257,
        abs=2e-13,
    )


@pytest.mark.parametrize(
    "config",
    [
        {"fs": 50},
        {"pole_rad_s": 0},
        {"pole_rad_s": np.nan},
        {"nominal_hz": 55},
        {"invalid": 50},
    ],
)
def test_reject_invalid_configuration(config):
    with pytest.raises(ValueError):
        Type3SOGIPLL(config=config)


def test_uniform_clock_checks_entire_chunk_before_state_change():
    model = Type3SOGIPLL()
    model.update(1.0, 0.5)
    for invalid in [[0.5001, 0.5003], [0.5, 0.5001], [np.nan, 0.5002]]:
        with pytest.raises(ValueError):
            model.update_many(np.ones(2), np.array(invalid))
    with pytest.raises(ValueError):
        model.update(1.0, 0.5003)
    assert model._clock == 0.5
    model.update(0.1, 0.5001)
    assert not model.update(np.nan).valid
    assert model._i2 == 0


@pytest.mark.parametrize("nominal", [50, 60])
def test_interruption_with_reacquisition_across_chunk_boundary(nominal):
    t, v, ref = signal(nominal, "dropout", 528800)
    model = Type3SOGIPLL(config={"nominal_hz": nominal})
    y = model.run(v[:, None])
    assert np.isnan(y[EVENT + model._zero_limit - 1 : RESTORE + model._startup]).all()
    assert np.isfinite(y[-200:]).all()
    model.reset()
    pieces = [
        model.update_many(v[a:b], t[a:b])
        for a, b in ((0, EVENT + 5), (EVENT + 5, RESTORE), (RESTORE, len(v)))
    ]
    np.testing.assert_array_equal(
        y,
        np.concatenate([np.where(ok, hz, np.nan) for _, hz, ok in pieces]),
    )
    assert np.isnan(ref[EVENT:RESTORE]).all()


def test_matched_accuracy_does_not_impute_missing_or_unobservable_frequency():
    _, _, ref = signal(60, "jump", 528800)
    assert np.isnan(ref[EVENT])
    valid = np.ones_like(ref, dtype=bool)
    subset = valid.copy()
    subset[EVENT + 1 : EVENT + 400] = False
    plain = ref.copy()
    plain[~subset] += 30.0
    row = score(ref, plain, ref, valid, subset, "jump")
    assert row["eligible"] == 1 and row["rmse_plain_hz"] == 0.0
    subset[EVENT + 400] = False
    bad = score(ref, plain, ref, valid, subset, "jump")
    assert bad["eligible"] == 0 and bad["rmse_plain_hz"] is None
    records = [dict(nominal=60, case="jump", **r) for r in [row] * 56 + [bad] * 4]
    assert summarize(records)["rmse_type3_hz"] is None
    records[-1].update(row)
    assert summarize(records)["rmse_type3_hz"] == 0.0
