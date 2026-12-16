# Inspect the paired results

The [executed Python notebook](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/codex/openfreqbench-relaunch/docs/notebooks/analysis.ipynb)
reads the demonstration's Parquet file, pairs by seed, waveform digest and
window, filters out incomplete measurements and plots the RMSE differences.

![Two paired realizations compared in three windows](assets/analysis.png)

Each point shows the RMSE of EKF minus zero crossing on the same input.
The sign reverses between early and later windows in these two realizations.
A positive value means the EKF error is larger. This demonstration cannot
establish the best method for another waveform.

Run these commands from the repository root.

```sh
python -m pip install -e ".[tables]" nbconvert ipykernel
python examples/demo.py --output artifacts/demo
python scripts/execute_notebook.py --tables artifacts/demo/tables --output artifacts/analysis.ipynb
```

The last cell demonstrates the grouped regression API with a synthetic
line of known slope. See the [calibration guide](dev/calibration.md) to
collect measured samples. The notebook also works with a different table
directory containing the same two methods and three windows.
