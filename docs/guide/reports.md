# Export and review

```bash
ofb study bundle artifacts/demo -o artifacts/private
ofb study verify-bundle artifacts/private
ofb study export artifacts/private --ieee -o artifacts/review
ofb publish artifacts/private --dry-run
```

The HTML file contains embedded figures, the experiment plan and score table. The vector SVGs, full-precision JSON, PDF and LaTeX tables live in `ieee/`. The first trace illustrates signed error. P10, P50 and P90 are sample-wise percentiles across valid runs. The paired scatter is RMSE of the first method minus RMSE of the second. Check the reported number of pairs before comparing errors.

The preview reveals only a plan digest, a synthetic scenario ID and the trial count. It never uploads anything. A private bundle is still a local research artifact and should be reviewed independently before transfer. See the [replication checklist](dev/repro.md).
