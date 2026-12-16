# Native phase reduction · issue 189

The EKF normally corrects its phase inside the principal interval. The native
kernel now returns that value directly when it is in `[0, 2π)`. It retains
`fmod` for all other values, including nonfinite values. This preserves the
original reduction outside the interval and avoids a library call for the
common case. The ABI, estimator configuration and seed schedule are unchanged.

## Reproduce on Linux

Use the same compiler and flags for both libraries. The baseline is the native
source at `47a274c`. The benchmark uses the current runner for both libraries.
Run from the repository root with the package and NumPy installed.

```sh
mkdir -p artifacts/perf030
git show 47a274c:native/ofb_kernels.cpp > artifacts/perf030/baseline.cpp
g++ -std=c++17 -O3 -fno-fast-math -ffp-contract=off -fno-exceptions -fno-rtti \
  -shared -fPIC artifacts/perf030/baseline.cpp -o artifacts/perf030/baseline.so
g++ -std=c++17 -O3 -fno-fast-math -ffp-contract=off -fno-exceptions -fno-rtti \
  -shared -fPIC native/ofb_kernels.cpp -o artifacts/perf030/candidate.so
python scripts/benchmark_native_phase.py \
  --baseline-library artifacts/perf030/baseline.so \
  --candidate-library artifacts/perf030/candidate.so \
  --output artifacts/perf030/benchmark.json
OFB_NATIVE_LIBRARY="$PWD/artifacts/perf030/candidate.so" python -m pytest \
  tests/integration/test_native.py tests/integration/test_native_abi.py \
  tests/integration/test_ibr_parallel.py tests/integration/test_native_phase.py
```

The benchmark checks exact predictions, masks, scores and input identity for
32 seeds with 1, 2 and 4 workers. It then times 128 realizations of the
1.6-second, 10 kHz IBR study, with both methods and master seed 42. Each worker
setting has two warmup pairs and 20 measured pairs, alternating execution
order. Timing includes streaming generation, scoring and hashing. Rendering
and file output are outside the timed interval. The JSON retains each pair,
wall and process CPU time, library hashes and basic environment information.

## Observed results

The local Linux container used g++ 14.2, Python 3.12 and an Intel Core Ultra 9
185H. The host was shared with other work. Measurements in milliseconds are
shown as p10 / median / p90. Paired changes are the median of each pair's
percentage change, which can differ from the change between marginal medians.

| Workers | Clock | Baseline | Candidate | Paired change |
| --- | --- | --- | --- | --- |
| 1 | Wall | 217.37 / 238.36 / 296.10 | 207.94 / 242.55 / 267.45 | −5.23% |
| 1 | CPU | 217.35 / 238.35 / 296.09 | 207.92 / 242.54 / 267.44 | −5.23% |
| 4 | Wall | 178.72 / 209.19 / 266.02 | 179.97 / 209.78 / 249.86 | +2.21% |
| 4 | CPU | 367.42 / 419.72 / 533.53 | 360.45 / 407.45 / 461.46 | −2.45% |

An earlier exploratory run with the same change measured paired CPU changes
of −9.60% and −5.58% for 1 and 4 workers. Wall changes were −9.60% and +0.11%.
The wide spread and shared host limit the strength of the performance claim.
Four-worker wall time showed no improvement in either run. Repeat on an idle
host and compare the saved pairs before making a deployment decision.

The native regression suite passed 32 tests against the compiled candidate.
The benchmark verified exact baseline parity for the declared workload.
Other compilers, platforms and workloads require their own measurements.
