"""Metadata and registry contracts for the former scaffold classes."""

from __future__ import annotations

import pytest

from openfreqbench.estimators.common.types import TuningSpec
from openfreqbench.estimators.monophasic.f0_pll.anf import ANFEstimator
from openfreqbench.estimators.monophasic.f0_pll.ddsrf_pll import DDSRFPLLEstimator
from openfreqbench.estimators.monophasic.f0_pll.dsogi_fll import DSOGIFLLEstimator
from openfreqbench.estimators.monophasic.f0_pll.epll import EPLLEstimator
from openfreqbench.estimators.monophasic.f1_kalman.adaptive_ekf import (
    AdaptiveEKFEstimator,
)
from openfreqbench.estimators.monophasic.f1_kalman.ckf import CKFEstimator
from openfreqbench.estimators.monophasic.f1_kalman.linear_kalman import (
    LinearKalmanEstimator,
)
from openfreqbench.estimators.monophasic.f2_window.dynamic_phasor import (
    DynamicPhasorEstimator,
)
from openfreqbench.estimators.monophasic.f2_window.goertzel import GoertzelEstimator
from openfreqbench.estimators.monophasic.f3_recursive.interp_zero_crossing import (
    InterpolatedZeroCrossingEstimator,
)
from openfreqbench.estimators.monophasic.f3_recursive.windowed_ls import (
    WindowedLeastSquaresEstimator,
)
from openfreqbench.estimators.monophasic.f4_data_driven.bilstm_regressor import (
    BiLSTMRegressorEstimator,
)
from openfreqbench.estimators.monophasic.f4_data_driven.gru_regressor import (
    GRURegressorEstimator,
)
from openfreqbench.estimators.monophasic.f4_data_driven.lstm_regressor import (
    LSTMRegressorEstimator,
)
from openfreqbench.estimators.monophasic.f4_data_driven.mlp_window import (
    MLPWindowRegressorEstimator,
)
from openfreqbench.estimators.monophasic.f4_data_driven.reservoir_echo import (
    ReservoirEchoStateEstimator,
)
from openfreqbench.estimators.monophasic.f4_data_driven.tcn_frequency import (
    TCNFrequencyEstimator,
)
from openfreqbench.estimators.monophasic.f4_data_driven.temporal_cnn import (
    TemporalCNNEstimator,
)
from openfreqbench.estimators.monophasic.f4_data_driven.transformer_regressor import (
    TransformerRegressorEstimator,
)
from openfreqbench.estimators.monophasic.f5_parametric.esprit import ESPRITEstimator
from openfreqbench.estimators.monophasic.f5_parametric.music import MUSICEstimator
from openfreqbench.estimators.monophasic.f5_parametric.prony import PronyEstimator
from openfreqbench.estimators.monophasic.f6_time_frequency.hilbert_freq import (
    HilbertFrequencyEstimator,
)
from openfreqbench.estimators.registry import EstimatorRegistry

ML_CLASSES = [
    GRURegressorEstimator,
    LSTMRegressorEstimator,
    BiLSTMRegressorEstimator,
    TemporalCNNEstimator,
    TCNFrequencyEstimator,
    TransformerRegressorEstimator,
    ReservoirEchoStateEstimator,
    MLPWindowRegressorEstimator,
]

_REQUIRED_DESCRIPTOR_KEYS = (
    "name",
    "family",
    "family_path",
    "complexity",
    "latency_type",
    "suggested_objective",
    "tuning_params",
)


@pytest.mark.parametrize(
    "cls",
    [
        ANFEstimator,
        DDSRFPLLEstimator,
        DSOGIFLLEstimator,
        EPLLEstimator,
        LinearKalmanEstimator,
        CKFEstimator,
        AdaptiveEKFEstimator,
        DynamicPhasorEstimator,
        GoertzelEstimator,
        InterpolatedZeroCrossingEstimator,
        WindowedLeastSquaresEstimator,
        PronyEstimator,
        MUSICEstimator,
        ESPRITEstimator,
        HilbertFrequencyEstimator,
        *ML_CLASSES,
    ],
)
def test_implemented_estimator_metadata(cls):
    assert cls.SPEC.name and cls.SPEC.family_path
    assert isinstance(cls.tuning_spec(), TuningSpec)
    assert set(_REQUIRED_DESCRIPTOR_KEYS).issubset(cls.descriptor())
    assert EstimatorRegistry.get(cls.SPEC.name) is cls
    assert not EstimatorRegistry.is_scaffold(cls.SPEC.name)


@pytest.mark.parametrize("cls", ML_CLASSES, ids=lambda c: c.SPEC.name)
def test_ml_metadata(cls):
    model = cls.model_spec()
    training = cls.training_spec()
    protocol = cls.data_protocol_spec()
    assert model.backend == "numpy" and model.pretrained_path is None
    assert model.sequence_length == 16 and model.hidden_dim == 12
    assert training.optimizer == "ridge"
    assert training.extra["model_id"].startswith(cls.NAME)
    assert training.extra["fitted"] == "readout and intercept"
    assert protocol.requires_calibration
    assert protocol.latency_samples == cls().structural_latency_samples()


def test_total_registered_estimator_count():
    """Keep at least the original 38 registered names."""
    count = len(EstimatorRegistry.list_names())
    assert count >= 38, f"Expected ≥38 registered estimators, got {count}"
