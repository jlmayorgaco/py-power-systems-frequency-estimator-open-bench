# Local experiment

Use a fresh Python 3.10 or newer environment in the source checkout. The initial run uses the packaged recipe and needs no downloaded dataset.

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
