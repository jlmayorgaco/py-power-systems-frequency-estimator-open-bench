"""Profile-derived runtimes remain synthetic and opt-in."""

import pytest

from openfreqbench.profiling.complexity import fit_complexity
from openfreqbench.profiling.complexity_emulation import apply_runtime_profile


def test_measured_profile_emits_scaled_synthetic_tte() -> None:
    fit = fit_complexity(
        [10, 20, 30],
        [100, 200, 300],
        estimator="measured-method",
        source="measured",
    )
    runtime = apply_runtime_profile(fit, 20, factor=2)
    assert runtime is not None
    assert runtime.base_tte_ns == 200
    assert runtime.synthetic_tte_ns == 400
    assert runtime.source == "synthetic"
    assert runtime.profile_source == "measured"
    assert apply_runtime_profile(fit, 20, use_profile=False) is None


def test_synthetic_fits_cannot_be_reemulated() -> None:
    fit = fit_complexity([1, 2], [1, 2], estimator="synthetic", source="synthetic")
    with pytest.raises(ValueError, match="measured source"):
        apply_runtime_profile(fit, 2)


@pytest.mark.parametrize(
    "kwargs",
    [{"input_size": 0}, {"factor": -1}, {"factor": float("nan")}],
)
def test_invalid_profile_scaling_is_rejected(kwargs) -> None:
    fit = fit_complexity([1, 2], [10, 20], estimator="method", source="measured")
    input_size = kwargs.pop("input_size", 2)
    with pytest.raises(ValueError):
        apply_runtime_profile(fit, input_size, **kwargs)


def test_actual_sleep_requires_explicit_request(monkeypatch) -> None:
    fit = fit_complexity(
        [1, 2],
        [1_000_000, 2_000_000],
        estimator="method",
        source="measured",
    )
    sleep_calls = []
    monkeypatch.setattr(
        "openfreqbench.profiling.complexity_emulation.time.sleep",
        sleep_calls.append,
    )
    apply_runtime_profile(fit, 1)
    assert not sleep_calls
    apply_runtime_profile(fit, 1, real_sleep=True)
    assert sleep_calls == [0.001]
