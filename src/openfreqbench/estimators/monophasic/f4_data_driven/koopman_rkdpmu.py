"""Delay-embedded extended dynamic mode decomposition with Gaussian observables.

A sliding history supplies past and one-step-advanced snapshots. Lift the two
voltage coordinates with radial basis functions at fixed centers. Estimate a
rank-truncated least squares advance operator, then decode its oscillatory mode
in the power-frequency band. This is a local implementation for this benchmark.
"""

from __future__ import annotations

from collections import deque
from typing import Any

import numpy as np

from openfreqbench.estimators.common.base import BaseEstimator
from openfreqbench.estimators.common.nominal import nominal_frequency
from openfreqbench.estimators.common.types import (
    EstimatorOutput,
    EstimatorSpec,
    TuningParam,
    TuningSpec,
)


class KoopmanRKDPMUEstimator(BaseEstimator):
    """Causal kernel EDMD with a held block estimate."""

    SPEC = EstimatorSpec(
        name="Koopman_RKDPMU",
        family="Data-Driven",
        family_path="monophasic/f4_data_driven",
        complexity="O(N r² + r³)",
        latency_type="causal",
        nominal_freq_hz=60.0,
        min_valid_freq_hz=40.0,
        max_valid_freq_hz=80.0,
    )

    @classmethod
    def default_config(cls) -> dict[str, Any]:
        return {
            "fs": 10_000.0,
            "window_size": 512,
            "rank": 8,
            "kernel": "rbf",
            "gamma": 0.1,
            "hop_size": 128,
        }

    @classmethod
    def tuning_spec(cls) -> TuningSpec:
        return TuningSpec(
            params=[
                TuningParam(
                    name="window_size",
                    default=512,
                    type="int",
                    values=[256, 512, 1024],
                    description="Snapshot window length for EDMD (samples).",
                ),
                TuningParam(
                    name="rank",
                    default=8,
                    type="int",
                    values=[4, 8, 16, 32],
                    description="Truncation rank r for the Koopman operator.",
                ),
                TuningParam(
                    name="gamma",
                    default=0.1,
                    type="float",
                    range=(0.01, 1.0, 6),
                    description="RBF kernel bandwidth gamma.",
                ),
            ],
            objective="RMSE_HZ",
        )

    def reset(self) -> None:
        self.NOMINAL_FREQ_HZ = nominal_frequency(self._config, self.SPEC)
        config = self._config
        self._n = int(config["window_size"])
        self._rank = int(config["rank"])
        self._hop = int(config["hop_size"])
        self._gamma = float(config["gamma"])
        self._fs = float(config["fs"])
        if not np.isfinite(self._fs) or not 160 < self._fs <= 1_000_000:
            raise ValueError("Invalid sample rate for power-frequency modes")
        self._lag = max(1, round(self._fs / 240))
        if (
            self._n <= self._lag + 2 * self._rank
            or self._hop < 1
            or not 2 <= self._rank <= 32
            or not 0 < self._gamma <= 10
            or config["kernel"] != "rbf"
        ):
            raise ValueError("Invalid Koopman delay, rank, hop or RBF configuration")
        self._history: deque[float] = deque(maxlen=self._n)
        self._count = 0
        self._value: float | None = None

    def structural_latency_samples(self) -> int:
        return self._n - 1

    def _mode(self) -> float | None:
        data = np.asarray(self._history, dtype=float)
        data -= np.mean(data)
        scale = np.std(data)
        if scale < 1e-12:
            return None
        data /= scale
        x, y = data[self._lag :], data[: -self._lag]
        features = [x, y]
        for a, b in (
            (1, 0),
            (0, 1),
            (-1, 0),
            (0, -1),
            (1, 1),
            (-1, -1),
            (1, -1),
            (-1, 1),
        ):
            features.append(np.exp(-self._gamma * ((x - a) ** 2 + (y - b) ** 2)))
        # Extend the dictionary for the larger ranks in the public tuning grid.
        for j in range(10, self._rank):
            angle = 2 * np.pi * (j - 10) / (self._rank - 10)
            features.append(
                np.exp(
                    -self._gamma
                    * ((x - 2 * np.cos(angle)) ** 2 + (y - 2 * np.sin(angle)) ** 2),
                ),
            )
        snapshots = np.array(features)
        before, after = snapshots[:, :-1], snapshots[:, 1:]
        try:
            u, s, vh = np.linalg.svd(before, full_matrices=False)
            r = min(self._rank, int(np.count_nonzero(s > 1e-9 * s[0])))
            if r < 2:
                return None
            reduced = u[:, :r].T @ after @ (vh[:r].T / s[:r])
            modes = np.linalg.eigvals(reduced)
        except np.linalg.LinAlgError:
            return None
        frequency = np.angle(modes) * self._fs / (2 * np.pi)
        valid = (frequency >= self.MIN_VALID_FREQ_HZ) & (
            frequency <= self.MAX_VALID_FREQ_HZ
        )
        if not np.any(valid):
            return None
        return float(frequency[valid][np.argmin(np.abs(np.abs(modes[valid]) - 1))])

    def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput:
        if not np.isfinite(voltage):
            self.reset()
        else:
            self._history.append(voltage)
            self._count += 1
            if self._count >= self._n and (self._count - self._n) % self._hop == 0:
                self._value = self._mode()
        return EstimatorOutput(
            frequency_hz=self.NOMINAL_FREQ_HZ if self._value is None else self._value,
            valid=self._value is not None,
        )
