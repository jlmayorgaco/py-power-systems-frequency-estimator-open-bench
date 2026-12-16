"""SHA-256 determinism checks for all seeded synthetic generator families."""

from collections.abc import Callable
import hashlib
from typing import Any

import numpy as np
import pandas as pd
import pytest

from openfreqbench.scenarios.generators import (
    generate_distorted_tone,
    generate_frequency_ramp,
    generate_frequency_step,
    generate_linear_chirp,
    inject_noise_and_dc,
)


def _signal_hash(signal: np.ndarray) -> str:
    return hashlib.sha256(
        np.ascontiguousarray(signal, dtype="<f8").tobytes(),
    ).hexdigest()


def _truth_hash(truth: pd.DataFrame) -> str:
    digest = hashlib.sha256()
    for column in truth.columns:
        digest.update(column.encode("utf-8"))
        digest.update(
            np.ascontiguousarray(truth[column].to_numpy(dtype="<f8")).tobytes(),
        )
    return digest.hexdigest()


def _realization_hash(signal: np.ndarray, truth: pd.DataFrame) -> str:
    digest = hashlib.sha256()
    digest.update(_signal_hash(signal).encode("ascii"))
    digest.update(_truth_hash(truth).encode("ascii"))
    return digest.hexdigest()


GENERATORS: tuple[
    tuple[str, Callable[..., tuple[np.ndarray, pd.DataFrame]], dict[str, Any]],
    ...,
] = (
    (
        "step",
        generate_frequency_step,
        {"f0_hz": 60.0, "steps": [(0.2, 1.0)], "fs_hz": 2000.0, "duration_s": 0.5},
    ),
    (
        "ramp",
        generate_frequency_ramp,
        {"f0_hz": 60.0, "rocof_hz_s": 2.0, "fs_hz": 2000.0, "duration_s": 0.5},
    ),
    (
        "chirp",
        generate_linear_chirp,
        {"f_start_hz": 50.0, "f_end_hz": 60.0, "fs_hz": 2000.0, "duration_s": 0.5},
    ),
    (
        "harmonics",
        generate_distorted_tone,
        {
            "f0_hz": 60.0,
            "fs_hz": 2000.0,
            "duration_s": 0.5,
            "harmonics": [(3, 0.05, 0.2), (5, 0.03, -0.1)],
            "interharmonics": [(155.0, 0.02, 0.3)],
        },
    ),
)


@pytest.mark.parametrize(("name", "generator", "parameters"), GENERATORS)
def test_same_seed_hashes_repeat_and_different_noise_seed_changes_signal(
    name,
    generator,
    parameters,
):
    signal_a, truth_a = generator(**parameters, seed=3100)
    signal_b, truth_b = generator(**parameters, seed=3100)
    assert _signal_hash(signal_a) == _signal_hash(signal_b), name
    assert _truth_hash(truth_a) == _truth_hash(truth_b), name

    # These deterministic generators correctly ignore seed for the clean wave.
    clean_other_seed, _ = generator(**parameters, seed=3101)
    assert _signal_hash(signal_a) == _signal_hash(clean_other_seed), name

    noisy_a, noisy_truth_a = inject_noise_and_dc(
        signal_a,
        truth_a,
        snr_db=25.0,
        color="white",
        seed=3100,
    )
    noisy_b, noisy_truth_b = inject_noise_and_dc(
        signal_b,
        truth_b,
        snr_db=25.0,
        color="white",
        seed=3100,
    )
    noisy_other, noisy_truth_other = inject_noise_and_dc(
        clean_other_seed,
        truth_a,
        snr_db=25.0,
        color="white",
        seed=3101,
    )
    assert _realization_hash(noisy_a, noisy_truth_a) == _realization_hash(
        noisy_b,
        noisy_truth_b,
    )
    assert _realization_hash(noisy_a, noisy_truth_a) != _realization_hash(
        noisy_other,
        noisy_truth_other,
    )


@pytest.mark.parametrize("color", ["white", "pink", "ar1"])
def test_colored_noise_truth_hash_is_stable_and_seed_changes_signal(color):
    base, truth = generate_frequency_ramp(
        f0_hz=60.0,
        rocof_hz_s=1.0,
        fs_hz=2000.0,
        duration_s=0.5,
    )
    first, first_truth = inject_noise_and_dc(
        base,
        truth,
        snr_db=20.0,
        color=color,
        seed=501,
    )
    repeated, repeated_truth = inject_noise_and_dc(
        base,
        truth,
        snr_db=20.0,
        color=color,
        seed=501,
    )
    changed, changed_truth = inject_noise_and_dc(
        base,
        truth,
        snr_db=20.0,
        color=color,
        seed=502,
    )
    assert _realization_hash(first, first_truth) == _realization_hash(
        repeated,
        repeated_truth,
    )
    assert _realization_hash(first, first_truth) != _realization_hash(
        changed,
        changed_truth,
    )
    assert _truth_hash(first_truth) == _truth_hash(truth) == _truth_hash(changed_truth)
