# Adversarial review of the researcher workflow

This record covers #214–#219 and the first local prototypes for #220 and #221. These are software experiments. They do not establish instrument conformity, field performance or an estimator ranking.

## Reproduction

Use a fresh environment and a checkout containing this change. Build a wheel with `python -m pip wheel . --no-deps -w dist`, install it with its dependencies, then change to an empty directory outside the checkout. The local Windows review installed a wheel into an isolated package directory and reused the development environment's dependencies.

```sh
ofb new-method method.py
ofb benchmark method.py --trials 2 --workers 2 -o exploratory
ofb benchmark method.py --seed 51000 --trials 60 --workers 6 -o report
ofb verify-benchmark report
```

For an audit, insert the [prospective lock](research-split.md) between the two runs using seed 51000 and retain both digests independently. Review the summary before making a claim. A successful verification says that the numbers are consistent. A split with incomplete support exits 3 and preserves the problem rows.

## Findings and regression checks

| Impact | Attack or diagnostic | Resolution and remaining boundary |
| --- | --- | --- |
| High | A 1,000 Hz common RMSE was accepted alongside a 0.1223 Hz marginal RMSE on almost the same set | Require the common sum of squared errors to fit inside the marginal total. Reject impossible summaries, single-method comparisons and repeated-input effects. Aggregate evidence alone cannot recover a lost mask. See `test_matrix_support.py` and the [impulse reconstruction](IMPULSE-SUPPORT.md). |
| High | A masked array or a boolean inside a list turned into a numeric frequency | Reject masked output before conversion, including masked scalar updates. Exercise explicit masks, incomplete support and fresh state in `test_research_method.py`. |
| High | Selectively dropping the eight hardest of 167 samples can reverse the sign of a comparison even when 159 samples remain | Show both marginal and shared support, withhold below 95% on any trial, and constrain the estimand to the observed intersection. The gate cannot remove informative missingness. |
| High | A rehashed false score, unrelated HTML or a malformed NPY member could mislead a reviewer or abort verification | Validate array type and bounds, regenerate planned inputs and rescore from traces. Compare CSV, JSON and HTML. Use `--expected-sha256` for the externally held digest. The unsigned local manifest does not authenticate a method or the binary figures. See `test_research_cli.py`. |
| High | A finite 1.7 × 10³⁰⁸ Hz output caused plotting to fail after every trial had finished | Preserve the prediction, withhold the nonfinite RMSE and mark values outside plotting range. Show validity gaps, isolated estimates and interval endpoints. A finite extreme that can be scored still incurs its full error. |
| Medium | Noise mislabeled as Gaussian impulses and scalar defaults drifting away from the fixed protocol | Verify the signed exponential impulses, grid, phase, sag, ramp, DC and reference independently in `test_research_physics.py`. Reject changed registry parameters. |
| Medium | A different waveform with the same timestamps could reuse stale executable output. Decimal truncation disagreed with Julia in 505 frames at six decimals over five records | Require an input digest echo and round-trip precision. Verify the digest before and after launch. Test high noise and dropped frames in `test_research_exchange.py`. The [bridge](../../examples/research_exchange/README.md) runs trusted executables from a checkout. |
| Medium | A lock saved inside the exploratory folder corrupted its inventory | Refuse nested locks and overwrites. Reject seed and input overlap. Separate verified splits from incomplete results in `test_research_split.py`. A lock covers one exploratory folder and carries no trusted timestamp. |

## Independent arithmetic

The initial stress control was [unfiltered positive crossings](../../examples/research_estimator.py) with seeds 41000–41059. It emitted values above 5 kHz on 126,155 of the 900,000 scored instants in the 0.05 pu Gaussian condition. Keeping those errors makes the control useful for testing failures. The starter instead smooths and rearms before another crossing. Its evaluation used new seeds 51000–51059. These two runs do not form a paired estimate of the change in the starter.

The independent implementation used scalar arithmetic, the saved time vectors and direct waveform equations. It verified 300 distinct signal identities, 1,260 window rows and 14 comparisons per run. For the first trial block the phase in cycles after the event is 30 + 60u − u² + 1/8, with u in seconds from the event. After one second use 89 + 58(u − 1) + 1/8. The regular derivative joins 60 and 58 Hz. A finite difference spanning the phase step would include its impulse and answer a different question.

Recompute each trial's RMSE as 1000 times the square root of the sum of squared Hz errors divided by the shared count. Resample the paired trial differences with PCG64 seed 40918 and linear percentile interpolation. The independent computation checked all 24 available endpoints. The maximum absolute discrepancy across scores, paired means and endpoints was below 5 × 10⁻¹⁰ mHz for both runs.

| Starter with seeds 51000–51059 | Mean candidate RMSE (mHz) | Mean ZeroCrossing RMSE (mHz) | Paired difference (mHz) | Pointwise 95% interval (mHz) |
| --- | ---: | ---: | ---: | ---: |
| First nominal cycle | 2866.62 | 8687.34 | −5820.72 | [−5832.53, −5809.04] |
| First 100 ms | 3312.47 | 4266.59 | −954.13 | [−958.71, −949.50] |
| 150–500 ms | 40.66 | 81.08 | −40.42 | [−43.12, −37.78] |

Twelve comparisons have intervals. Both impulse comparisons are withheld. The shared count ranged from 7,871 to 11,804 of 15,000, always below the required 14,250. Using only the two best-covered methods after seeing this result would change the estimand. Constant-frequency cases permit a constant 60 Hz output to score perfectly. Keep the event windows and the baselines' default configurations visible.

## Review limits

- The first planned event is shown even when tracking fails. Review HTML at narrow and desktop widths. Inspect vector exports at full size.
- Candidate files can change process-wide state. Fresh modules do not isolate imports, global randomness, environment variables or warning filters. Record dependencies and use a deterministic local generator. Run only trusted software.
- Window scores reflect the available output at each instant, including held values. A sample update may repeat an older estimate. A full-record estimator can read ahead. Neither mode establishes information age, acquisition delay or execution cost.
- The next qualification needs an independently measured time reference, an agreed latency budget and a blind replication. Keep the larger 16-method, 40-condition study in #209 separate from this five-condition starter.
