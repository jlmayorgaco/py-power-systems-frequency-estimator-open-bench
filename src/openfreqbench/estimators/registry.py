"""Built-in estimator registrations and explicit scaffold status."""

from __future__ import annotations

from typing import Any, ClassVar

from openfreqbench.estimators.common.base import BaseEstimator
from openfreqbench.estimators.common.baseline_passthrough import BaselinePassthrough
from openfreqbench.estimators.monophasic.f0_pll.anf import ANFEstimator
from openfreqbench.estimators.monophasic.f0_pll.ddsrf_pll import DDSRFPLLEstimator
from openfreqbench.estimators.monophasic.f0_pll.dsogi_fll import DSOGIFLLEstimator
from openfreqbench.estimators.monophasic.f0_pll.epll import EPLLEstimator
from openfreqbench.estimators.monophasic.f0_pll.sogi_fll import SOGIFLLEstimator
from openfreqbench.estimators.monophasic.f0_pll.sogi_pll import SOGIPllEstimator
from openfreqbench.estimators.monophasic.f0_pll.srf_pll import SRFPLLEstimator
from openfreqbench.estimators.monophasic.f1_kalman.adaptive_ekf import (
    AdaptiveEKFEstimator,
)
from openfreqbench.estimators.monophasic.f1_kalman.ckf import CKFEstimator
from openfreqbench.estimators.monophasic.f1_kalman.ekf_freq import EKFFreqEstimator
from openfreqbench.estimators.monophasic.f1_kalman.linear_kalman import (
    LinearKalmanEstimator,
)
from openfreqbench.estimators.monophasic.f1_kalman.raekf import RAEKFEstimator
from openfreqbench.estimators.monophasic.f1_kalman.ukf import UKFEstimator
from openfreqbench.estimators.monophasic.f2_window.dynamic_phasor import (
    DynamicPhasorEstimator,
)
from openfreqbench.estimators.monophasic.f2_window.fft_peak import FFTPeakEstimator
from openfreqbench.estimators.monophasic.f2_window.goertzel import GoertzelEstimator
from openfreqbench.estimators.monophasic.f2_window.ipdft import IpDFTEstimator
from openfreqbench.estimators.monophasic.f2_window.tft import TFTEstimator
from openfreqbench.estimators.monophasic.f3_recursive.interp_zero_crossing import (
    InterpolatedZeroCrossingEstimator,
)
from openfreqbench.estimators.monophasic.f3_recursive.rdft import RDFTEstimator
from openfreqbench.estimators.monophasic.f3_recursive.rls import RLSEstimator
from openfreqbench.estimators.monophasic.f3_recursive.rls_vff import RLSVFFEstimator
from openfreqbench.estimators.monophasic.f3_recursive.windowed_ls import (
    WindowedLeastSquaresEstimator,
)
from openfreqbench.estimators.monophasic.f3_recursive.zero_crossing import (
    ZeroCrossingEstimator,
)
from openfreqbench.estimators.monophasic.f4_data_driven.bilstm_regressor import (
    BiLSTMRegressorEstimator,
)
from openfreqbench.estimators.monophasic.f4_data_driven.gru_regressor import (
    GRURegressorEstimator,
)
from openfreqbench.estimators.monophasic.f4_data_driven.koopman_rkdpmu import (
    KoopmanRKDPMUEstimator,
)
from openfreqbench.estimators.monophasic.f4_data_driven.lstm_regressor import (
    LSTMRegressorEstimator,
)
from openfreqbench.estimators.monophasic.f4_data_driven.mlp_window import (
    MLPWindowRegressorEstimator,
)
from openfreqbench.estimators.monophasic.f4_data_driven.pi_gru import PIGRUEstimator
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
from openfreqbench.estimators.monophasic.f6_time_frequency.teager_kaiser import (
    TeagerKaiserEstimator,
)


class EstimatorRegistry:
    _registry: ClassVar[dict[str, type[BaseEstimator]]] = {}
    _scaffold_classes: ClassVar[frozenset[type[BaseEstimator]]] = frozenset()

    @classmethod
    def register(cls, estimator_cls: type[BaseEstimator]) -> type[BaseEstimator]:
        """Register an estimator class by its SPEC.name."""
        cls._registry[estimator_cls.SPEC.name] = estimator_cls
        return estimator_cls

    @classmethod
    def get(cls, name: str) -> type[BaseEstimator]:
        if name not in cls._registry:
            raise KeyError(
                f"Estimator {name!r} not registered. Available: {sorted(cls._registry)}",
            )
        return cls._registry[name]

    @classmethod
    def is_scaffold(cls, name: str) -> bool:
        """Return whether the registered class is an unimplemented scaffold."""
        return cls.get(name) in cls._scaffold_classes

    @classmethod
    def build(
        cls,
        name: str,
        config: dict[str, Any] | None = None,
        # backward-compat alias
        params: dict[str, Any] | None = None,
    ) -> BaseEstimator:
        """Instantiate a registered estimator with an optional config dict."""
        merged = {**(params or {}), **(config or {})}
        return cls.get(name)(config=merged or None)

    @classmethod
    def list_names(cls) -> list[str]:
        return sorted(cls._registry)

    @classmethod
    def list_descriptors(cls) -> list[dict[str, Any]]:
        """Full descriptor dict for every registered estimator."""
        return [cls._registry[n].descriptor() for n in sorted(cls._registry)]

    @classmethod
    def list_by_family(cls) -> dict[str, list[str]]:
        """Names grouped by SPEC.family_path."""
        out: dict[str, list[str]] = {}
        for name in sorted(cls._registry):
            klass = cls._registry[name]
            fp = klass.SPEC.family_path or "other"
            out.setdefault(fp, []).append(name)
        return out


EstimatorRegistry.register(BaselinePassthrough)
EstimatorRegistry.register(SOGIPllEstimator)
EstimatorRegistry.register(SOGIFLLEstimator)
EstimatorRegistry.register(SRFPLLEstimator)
EstimatorRegistry.register(EKFFreqEstimator)
EstimatorRegistry.register(RAEKFEstimator)
EstimatorRegistry.register(FFTPeakEstimator)
EstimatorRegistry.register(IpDFTEstimator)
EstimatorRegistry.register(ZeroCrossingEstimator)
EstimatorRegistry.register(RDFTEstimator)
EstimatorRegistry.register(TeagerKaiserEstimator)

EstimatorRegistry.register(UKFEstimator)
EstimatorRegistry.register(TFTEstimator)
EstimatorRegistry.register(RLSEstimator)
EstimatorRegistry.register(RLSVFFEstimator)
EstimatorRegistry.register(KoopmanRKDPMUEstimator)
EstimatorRegistry.register(PIGRUEstimator)

EstimatorRegistry.register(DDSRFPLLEstimator)
EstimatorRegistry.register(DSOGIFLLEstimator)
EstimatorRegistry.register(EPLLEstimator)
EstimatorRegistry.register(ANFEstimator)
EstimatorRegistry.register(LinearKalmanEstimator)
EstimatorRegistry.register(CKFEstimator)
EstimatorRegistry.register(AdaptiveEKFEstimator)
EstimatorRegistry.register(GoertzelEstimator)
EstimatorRegistry.register(DynamicPhasorEstimator)
EstimatorRegistry.register(InterpolatedZeroCrossingEstimator)
EstimatorRegistry.register(WindowedLeastSquaresEstimator)
EstimatorRegistry.register(PronyEstimator)
EstimatorRegistry.register(MUSICEstimator)
EstimatorRegistry.register(ESPRITEstimator)
EstimatorRegistry.register(HilbertFrequencyEstimator)
EstimatorRegistry.register(GRURegressorEstimator)
EstimatorRegistry.register(LSTMRegressorEstimator)
EstimatorRegistry.register(BiLSTMRegressorEstimator)
EstimatorRegistry.register(TemporalCNNEstimator)
EstimatorRegistry.register(TCNFrequencyEstimator)
EstimatorRegistry.register(TransformerRegressorEstimator)
EstimatorRegistry.register(ReservoirEchoStateEstimator)
EstimatorRegistry.register(MLPWindowRegressorEstimator)
