import numpy as np
import pytest

from openfreqbench.application.compute_model import (
    ComputeModel,
    ComputeModelConfig,
    apply,
)


def test_composition_order_and_fast_mode() -> None:
    config = ComputeModelConfig(
        deadtime_ns=10,
        throttle_factor=2,
        sleep_ns=100,
        fast_mode=True,
    )
    assert apply(config, 5).effective_tte_ns == 30


def test_seeded_jitter_is_local_and_reproducible() -> None:
    np.random.seed(123)
    before = np.random.get_state()
    config = ComputeModelConfig(jitter_distribution="normal", jitter_sigma_ns=3, seed=9)
    a = ComputeModel(config).apply_batch([100] * 8)
    b = ComputeModel(config).apply_batch([100] * 8)
    after = np.random.get_state()
    assert np.array_equal(a, b)
    assert all(np.array_equal(x, y) for x, y in zip(before, after, strict=True))


def test_uniform_jitter_and_clamp() -> None:
    model = ComputeModel(
        ComputeModelConfig(
            jitter_distribution="uniform",
            jitter_amplitude_ns=5,
            seed=4,
        ),
    )
    values = model.apply_batch([0] * 100)
    assert np.all(values >= 0)
    assert np.all(values <= 5)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"deadtime_ns": -1},
        {"throttle_factor": 0.9},
        {"jitter_distribution": "bad"},
        {"sleep_ns": -1},
    ],
)
def test_invalid_config_reports_field(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        ComputeModelConfig(**kwargs)  # type: ignore[arg-type]


def test_batch_rejects_invalid_tte() -> None:
    with pytest.raises(ValueError):
        ComputeModel(ComputeModelConfig()).apply_batch(np.array([1, -1]))
