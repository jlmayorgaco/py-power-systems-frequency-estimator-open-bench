# Reproducibility checklist

Start with a new checkout. Set the numeric thread limits before Python imports NumPy. This POSIX example uses the supplied master seed 42. The Python random module is unused by this study. Its missing seed is recorded as null.

```bash
export OPENBLAS_NUM_THREADS=1
export MKL_NUM_THREADS=1
export OMP_NUM_THREADS=1
git rev-parse HEAD
git status --short
ofb study init replica.yaml
python -c "from pathlib import Path; import yaml; p=Path('replica.yaml'); d=yaml.safe_load(p.read_text()); d['master_seed']=42; p.write_text(yaml.safe_dump(d))"
ofb study run replica.yaml --engine python --profiles -o artifacts/replica
ofb study verify artifacts/replica
python -m pip freeze > artifacts/replica/environment.txt
```

1. Archive `run.json`, `tte_summary.json`, the exact recipe, the clean commit SHA and the private environment file. Review paths and credentials before sharing environment data.
2. Check library digest, compiler flags, backend, machine, thread limits and program versions using the [machine profile](profiling.md).
3. Compare seeds, signal hashes, prediction identities, masks, valid counts and failure states before comparing scores. Record any numeric tolerances in advance.
4. Keep evaluation and tuning seeds separate. Freeze the selected configuration, time budget, windows and inclusion rules. Explain every excluded pair.
5. Rebuild from [the private bundle](../reports.md) and keep its expected hash separately. Verify results after relocation.


## Cross-host check for the frame controls

Run `python scripts/profile_estimators.py --output artifacts/check` on each
host, then compare the two `summary.json` files with
`python scripts/repro_check.py --left A/summary.json --right B/summary.json`.
The shell wrapper `sh scripts/repro_check.sh` accepts the same flags.
Signals, seed, suite digest, scenario, method, SNR and frame counts define
the comparison. Each finite value must meet
`abs(candidate - baseline) <= atol + rtol * abs(baseline)`.
Defaults are `--atol 1e-9 --rtol 1e-7`. The checked-in Windows reference in
`tests/fixtures/frame-golden.json` covers only the two windowed controls.
Rebaseline only after reviewing documented algorithm or numerical changes.

For repeated runs on one host, the JSON hash covers the stable result records
in their execution order, serialized with sorted keys. Prediction hashes use
little-endian float64 bytes. Observed CPU and wall times are excluded.
Cross-host comparisons use the numeric columns, allowing roundoff.

## Resume a YAML recipe from this checkout

For `ofb run recipe.yaml --resume`, each completed estimator and scenario entry has a `pair_identity` and a `report_sha256` in `.ofb_checkpoint.json`. The runner checks the scenario settings, the estimator's explicit recipe parameters and resolved defaults (including omitted policy defaults), seed start, trial count, metric settings and saved report bytes before skipping a pair. A changed pair runs again. Other verified pairs remain reusable. Older checkpoints without this evidence run each requested pair once to establish it. Use `--status` to inspect progress without changing the checkpoint.

Keep one estimator ID per recipe in both `ofb run` and `ofb smoke`. Compare two settings of IpDFT in separate recipes and output directories to keep both reports. Multiple parameter sets for a scenario still use the scenario entry names. Unrecognized estimator parameter names, including misspelled policy keys, are errors. Recipe parameters participate in the identity even if an explicit default has the same numerical effect as omitting it.

A smoke pair's `report.json` includes an `artifact_identity` for its recipe and tuning choices. A recipe fingerprint identifies inputs, while a report digest detects changes to a saved file. Use trusted local files and a fresh directory after switching software revision, runtime or external input data. Archive the exact recipe alongside the results.
