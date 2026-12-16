# Frequency-step window contrast protocol

## Hypothesis frozen before reserved seeds

For local `EKF_Freq` (A) and local `ZeroCrossing` (B), define

```text
C = [RMSE(A, 100 ms) - RMSE(B, 100 ms)]
  - [RMSE(A, one nominal cycle) - RMSE(B, one nominal cycle)]
```

The primary null is `C = 0`; the two-sided alternative is that the relative
advantage changes with window length. The smallest practically relevant
contrast is fixed at 0.1 Hz. Use 60 Hz nominal, so one cycle is 1/60 s, and a
100 ms window. The required valid coverage is at least 95% in every method ×
window × sign × seed cell. Use the same signal realization for the methods and
both windows for each seed and sign. The reference frequency is the scenario's
sample-wise truth derived from its phase convention.

## Pilot evidence and sample size

The current eligible pilot output is `artifacts/pilot-eligible-v1.json`, recipe
SHA-256 `096c04d9f5fd8755504d88d92b760fdc489d6126137a88332dab6fde21ba907c`.
It has three planned seeds (42–44) for the positive 60→61 Hz step and scores
only the `[1.5, 2.0)` s post-step window. The observed RMSE is 1.124471 Hz for
EKF_Freq and 0.000003 Hz for ZeroCrossing on each seed, with 100% coverage.
Those repeated deterministic values do not estimate variation of `C`; there is
no one-cycle result and no negative step in that output. Thus the target
contrast has zero complete pilot pairs and a confirmatory sample size cannot be
estimated from this pilot. Keep the three existing seeds as exploratory only;
do not consume reserved seeds until a non-reserved pilot records both windows
and both step signs.

## Registered non-reserved pilot extension

Before executing the extension, the analysis is fixed as follows: 16 independent
noise seeds, `310001` through `310016`, separate from 42–44; one 0.01 pu AWGN
realization per seed reused across both step signs and both methods; phase-
continuous 60→59 Hz and 60→61 Hz steps at 0.5 s; nominal 60 Hz and 10 kHz
sampling. The one-cycle window is `[0.5, 0.5 + 1/60)` s and the 100 ms window is
`[0.5, 0.6)` s. Each window starts at the event and measures its response;
coverage must be at least 95% in each method/window/sign cell. The primary
contrast and 0.1 Hz margin above are unchanged.

Freeze the sample-size rule before computing the contrast: target 80% power,
family-wise alpha 0.05, Bonferroni over the pooled primary interval and the two
sign-specific intervals, two-sided. The independent unit is the seed cluster;
the two signs are averaged within seed for the pooled primary contrast. Use the
observed standard deviation `s` of the complete pooled seed contrasts and the
one-sample normal approximation
`N = ceil(((z[1 - 0.05/(2*3)] + z[0.80]) * s / 0.1)^2)`.
This is a planning estimate from a small exploratory pilot, not a confirmatory
sample-size guarantee. If fewer than two complete seed clusters remain or
observed variance is zero, report N as not estimable. These seeds are
exploratory, not reserved or confirmatory.

### Non-reserved pilot result

The frozen run is stored in `artifacts/pilot-window-contrast-16seeds.json` and
`artifacts/pilot-window-contrast-16seeds.csv`. The output contains 128 rows
(exactly 8 per seed), 32 unique seed/sign signal hashes, 16 complete pooled
seed clusters, 100% valid coverage in every cell, and no excluded pairs. The
primary contrast is +0.313502 Hz; its Bonferroni-adjusted 98.333% percentile
interval is [+0.306741, +0.320476] Hz. The negative-step contrast is +0.198720
Hz [0.170619, 0.227259]; the positive-step contrast is +0.428285 Hz
[0.407858, 0.449650]. These exploratory results exceed the registered margin
for this synthetic realization and configuration; they do not certify a
general estimator advantage.

The registered normal-approximation formula returns N=1 from the observed
seed-cluster SD of 0.011852 Hz and the 0.1 Hz target. Treat this only as the
arithmetic output of the prespecified planning rule: a one-cluster study cannot
estimate variance, produce the required bootstrap interval, or support a
confirmatory conclusion. The 16-seed extension is the available variance
estimate and remains exploratory; no reserved seeds were used. A formal design
should account for pilot variance uncertainty and retain enough independent
seed clusters for its interval and diagnostics rather than taking N=1 as an
operational recommendation.

## Estimation and decision

`paired_window_contrasts` pairs by seed, sign, window, scenario identity and
signal SHA-256. It computes the contrast per seed and sign. The primary pooled
statistic averages the two sign-specific contrasts within each complete seed;
the bootstrap resamples seed clusters so the two signs stay together. Per-sign
results are secondary. Report planned seeds, observed pairs, eligible pairs,
and exclusions. The interval uses a percentile bootstrap; Bonferroni-adjusted
confidence levels cover the pooled and two sign-specific intervals at family
alpha 0.05. A result is directional only when the adjusted interval lies
entirely beyond +0.1 Hz or −0.1 Hz. Otherwise report it as inconclusive.

An incomplete pair, status other than `ok`, signal/scenario mismatch, missing
metric, or coverage below 95% is excluded from the estimate and counted by
reason. It remains in the planned denominator. Never impute it or pair across
seeds. This is a new synthetic protocol and does not pool P03 records or imply
parity with P03 methods. The original 42–44 pilot cannot answer the primary hypothesis.
Do not infer a window effect from
its single 500 ms scoring interval.
