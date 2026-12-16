# Local experiment

The signed 0.3.0 release supports the paired example below. The [40 × 28 matrix](matrix.md) and [separate reference command](reference.md) require a 0.4.0 source checkout.

Use Python 3.10–3.13 and a fresh virtual environment. Download the [release assets][downloads] and follow the [signature verification instructions](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/main/README.md#verify-a-signed-release). Use the version shown on the release page if it differs from this checkout. From the download folder, run the following commands.

```bash
python -m pip install ./openfreqbench-0.3.0-py3-none-any.whl
ofb study run --engine python --runs 2 --workers 1 -o first
ofb study verify first
ofb study report first --window-ms 50 -o first-50ms
```

Open `first/report/index.html` and `first-50ms/index.html`. The first comparison produces twelve scores from two trials, two methods and three windows.

[downloads]: https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/releases/latest

## Run from a source checkout

In a separate environment, run the following commands from the repository root. The initial run uses the packaged recipe and needs no downloaded dataset.

```bash
python -m pip install -e ".[dev]"
ofb study init example.yaml
ofb study plan example.yaml --engine python
ofb study run example.yaml --engine python --profiles -o artifacts/demo
ofb study verify artifacts/demo
ofb study report artifacts/demo --window-ms 50 -o artifacts/short
```

Use a new directory for each result. Open `artifacts/demo/report/index.html` for scores. Compare `windows.csv` in the two reports using the seed, method, window and prediction identity. See the [profiling field guide](dev/profiling.md) and the [replication checklist](dev/repro.md).

For an optional C++ run, build with `python scripts/build_native.py --compiler g++` on Linux. Supply `--engine native --library build/native/ofb_kernels.so`. Reproduce the study with the same recipe. Verify numerical agreement before comparing performance.
