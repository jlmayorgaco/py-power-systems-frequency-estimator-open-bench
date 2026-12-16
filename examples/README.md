# Run a two-trial study

From the repository root, activate a Python 3.10+ virtual environment.

```sh
python -m pip install -e ".[tables]"
python examples/demo.py --output artifacts/demo
```

Use `--open` to view the local report. Headless runs leave the browser closed.
Open `index.html` for the paired results, `ieee/report.pdf` for the paper-ready
figures, and `tables/report.xlsx` for one row per seed, method and window.
Two trials produce twelve scores. The sample-level Parquet includes the
reference, predictions and validity masks. `study/evidence` preserves the
original trials for verification and rescoring.

If the directory exists, choose a different name. Install the `tables` extra
in the interpreter running the script if the Excel or Parquet import fails.
The one-minute CI budget covers the demonstration after installation.
The example uses Python on the CPU, so it needs no native compiler or server.
See [the output reference](../docs/guide/dev/artifact-reference.md) for example figures and a file inventory from a larger study.
