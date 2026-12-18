"""Regression tests for model provenance and calibration leakage."""

import subprocess
import sys

import numpy as np
import pytest

from openfreqbench.application.model_inventory import (
    _corpus,
    array_identity,
    calibration_digest,
    inventory,
    validate_learned_evidence,
    weight_identity,
)
from openfreqbench.estimators.registry import EstimatorRegistry


def test_inventory_covers_registered_family_without_torch() -> None:
    rows = inventory()
    expected = {
        name
        for name in EstimatorRegistry.list_names()
        if EstimatorRegistry.get(name).SPEC.family_path == "monophasic/f4_data_driven"
    }
    assert {row["name"] for row in rows} == expected
    assert len(rows) == len(expected) == 10
    assert {row["kind"] for row in rows} == {
        "random_features",
        "numerical",
        "checkpoint",
    }
    assert all(row["future_samples"] == 0 for row in rows)
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from openfreqbench.application.model_inventory import inventory; "
            "inventory(); assert 'torch' not in sys.modules",
        ],
        check=True,
    )


def test_fitted_identity_covers_readout_encoder_and_intercept() -> None:
    estimator = EstimatorRegistry.build("MLP_Window")
    before = weight_identity(estimator)
    assert {"encoder.0", "encoder.1", "readout", "intercept"} == set(before["arrays"])
    assert before == weight_identity(EstimatorRegistry.build("MLP_Window"))
    model = estimator._model
    changed = array_identity(
        {
            **{f"encoder.{i}": w for i, w in enumerate(model.encoder)},
            "readout": model.readout,
            "intercept": np.asarray(model.intercept + 1),
        },
    )
    assert changed["sha256"] != before["sha256"]


def test_array_identity_includes_shape_dtype_and_name() -> None:
    x = np.arange(4, dtype=np.float64)
    identity = array_identity({"x": x})["sha256"]
    assert identity == array_identity({"x": x.astype(">f8")})["sha256"]
    assert identity != array_identity({"x": x.reshape(2, 2)})["sha256"]
    assert identity != array_identity({"x": x.astype("f4")})["sha256"]
    assert identity != array_identity({"y": x})["sha256"]
    with pytest.raises(ValueError):
        array_identity({"x": np.array([np.nan])})


def test_split_and_leakage_guard() -> None:
    x, _ = _corpus(10_000, 512)
    assert calibration_digest() != calibration_digest(window_samples=256)
    for equivalent in (-x[0], x[0][::-1], x[0].astype("f4"), -x[0][::-1].astype("f4")):
        with pytest.raises(ValueError, match="matches"):
            validate_learned_evidence("MLP_Window", voltages=equivalent)
    with pytest.raises(ValueError, match="seed"):
        validate_learned_evidence("MLP_Window", evaluation_seed=197040)
    with pytest.raises(ValueError, match="matches"):
        validate_learned_evidence("MLP_Window", voltages=2 * x[3])
    with pytest.raises(ValueError, match="matches"):
        validate_learned_evidence(
            "MLP_Window",
            voltages=np.concatenate((np.zeros(256), x[3])),
        )
    with pytest.raises(ValueError, match="seed"):
        validate_learned_evidence("MLP_Window", evaluation_seed=197041)
    validate_learned_evidence("MLP_Window", evaluation_seed=123, voltages=np.zeros(512))
    with pytest.raises(ValueError, match="provenance"):
        validate_learned_evidence("PI_GRU")
    validate_learned_evidence("Koopman_RKDPMU")


def test_unfitted_identity_rejected() -> None:
    with pytest.raises(ValueError, match="no fitted"):
        weight_identity(object())
