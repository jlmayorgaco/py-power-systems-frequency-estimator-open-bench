# Paired effects and uncertainty

This command requires OpenFreqBench 0.3.0 or later. Compare the RMSE of two methods on the same saved trials. The effect is candidate minus baseline in Hz, so a negative value favors the candidate. Each window reports planned, observed and eligible pairs, exclusions and the mean difference. A percentile bootstrap resamples whole pairs with the specified seed and confidence level. An interval requires at least two eligible pairs. A single trial cannot support a significance claim.

The command verifies the study evidence and recomputes window scores from its saved predictions and reference. Missing or failed scores remain visible in the pair export and never become zero differences. Additional methods in the study are listed in the JSON output and are outside the selected comparison. The interval describes resampling of the available paired trials and can be unstable with few seeds.

## Run locally

```console
ofb study run --engine python --runs 3 --output artifacts/paired-effects-demo
ofb compare artifacts/paired-effects-demo --baseline ZeroCrossing --candidate EKF_Freq --seed 42 --resamples 2000 --confidence 0.95 --output artifacts/paired-effects-export
```

The output directory must be new. `windows.csv` contains the window summaries, `pairs.csv` contains the individual paired scores and exclusion reasons, and `effects.json` contains the full export and plan identity. Repeating the comparison with the same evidence and settings reproduces the intervals. The example uses synthetic study evidence and does not run estimators again during comparison.
