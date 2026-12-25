"""Count and time the periodogram search of WLS against window length (#305).

Prints criterion evaluations per search, then the search time relative to the
previous window length. Each length is four times the previous one, so a cost
linear in N tends to a ratio of 4 and a quadratic cost to 16. Times depend on
the host; only the counts are deterministic. Set OPENBLAS_NUM_THREADS=1 before
running, because threaded dot products distort the ratios at large N.
"""

from __future__ import annotations

from functools import partial
import timeit

import numpy as np

from openfreqbench.estimators.monophasic.f3_recursive.windowed_ls import (
    WindowedLeastSquaresEstimator,
)

FS = 10_000.0
LENGTHS = (256, 1024, 4096, 16384, 65536)


def count_evaluations(estimator: WindowedLeastSquaresEstimator, y: np.ndarray) -> int:
    """Return how many times one search evaluates the criterion."""
    calls = []
    criterion = estimator._criterion

    def counted(y: np.ndarray, f: float) -> float:
        calls.append(f)
        return criterion(y, f)

    estimator._criterion = counted
    estimator._periodogram_search(y)
    estimator._criterion = criterion
    return len(calls)


def main() -> None:
    for policy in ("periodogram-v1", "real-ls-v1"):
        previous = None
        for n in LENGTHS:
            estimator = WindowedLeastSquaresEstimator(
                {"window_size": n, "criterion_policy": policy},
            )
            y = np.cos(2.0 * np.pi * 60.0 * np.arange(n) / FS + 0.4)
            evaluations = count_evaluations(estimator, y)
            seconds = min(
                timeit.repeat(
                    partial(estimator._periodogram_search, y),
                    number=5,
                    repeat=7,
                ),
            )
            ratio = "-" if previous is None else f"{seconds / previous:.2f}"
            previous = seconds
            print(f"{policy:15s} N={n:6d} evaluations={evaluations} time_ratio={ratio}")


if __name__ == "__main__":
    main()
