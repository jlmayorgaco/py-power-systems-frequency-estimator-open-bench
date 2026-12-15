"""Compare an offline Python estimator against the predictions of an existing study."""

import argparse
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from scipy.signal import hilbert, savgol_filter

from openfreqbench.adapters.python_function import python_function
from openfreqbench.runners.external import compare_csv, predict_study


def estimate(
    t_s: NDArray[np.float64],
    v_pu: NDArray[np.float64],
) -> NDArray[np.float64]:
    """Illustrative offline estimate using Hilbert phase and a centered 20 ms derivative.

    This uses future samples. Do not interpret it as a causal PMU implementation.
    Replace this function with your own algorithm and change the method ID below.
    """
    dt = float(t_s[1] - t_s[0])
    half = max(1, round(0.010 / dt))
    if len(t_s) < 2 * half + 1:
        return np.full(t_s.size, np.nan)
    cycles = np.unwrap(np.angle(hilbert(v_pu))) / (2 * np.pi)
    hz = savgol_filter(cycles, 2 * half + 1, polyorder=2, deriv=1, delta=dt)
    hz[:half] = np.nan
    hz[-half:] = np.nan
    return np.asarray(hz, dtype=np.float64)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    parser.add_argument("predictions", type=Path, help="New folder for prediction CSVs")
    parser.add_argument("output", type=Path, help="New folder for the comparison")
    args = parser.parse_args()
    method = python_function("HilbertSG20ms-v1", estimate)
    predict_study(args.study, args.predictions, method)
    print(compare_csv(args.study, args.predictions, method.name, args.output))


if __name__ == "__main__":
    main()
