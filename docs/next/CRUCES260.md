# Cycle loss at the rising-crossing limit · #260

Exploratory evidence for [#227](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/227) and [#238](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/238). The [#253 controls](CRUCES253.md) and #254 detector ledgers are reproduced in controls253_254.json. No estimator default changes.

Run from the repository root in the development environment.

```sh
python -m scripts.cycle260 --output artifacts/cycle260
python -m pytest tests/test_cycle260.py
```

Choose a new output directory on each run. scores.csv contains each fixed-time comparison, events.json retains fractional crossing time, delivery index, candidate, age and delay, and boundary.png plots the 80.1 Hz step. The matrix uses 10 and 12 kHz, 50 and 60 Hz starting grids, ascending and descending steps and ramps, signed phase jumps, isolated and burst inversions, plateaus, sample-and-hold loss and a physical half-frequency component. The #254 arms use the same causal mean and minimum spacing rules, scaled to sample rate.

## Policy

alternating260 observes both polarities. Two successive half-periods must agree within 12% of their mean. Their sum gives the candidate full period. Reject an inconsistent pair or a candidate above 80 Hz, allowing 10^-8 Hz for arithmetic. Invalidate immediately on rejection and after 1.5 last-estimated periods without a fresh decision. Re-acquire on a subsequent consistent in-band pair. The first two crossings establish the history. A rejected event still supplies the next half-period history. Values remain in the ledger when invalid.

A long rising interval with intervening falling and rising crossings suggests a suppressed rising detection. Consistent observed half-periods support a physical long period. If both polarities are suppressed, or a physical waveform has indistinguishable crossings, the observations cannot establish the true cycle count. The policy can still accept an alias. It cannot identify the fundamental of arbitrary harmonic mixtures. The 80 Hz bound is a declared operating limit, and the 12% consistency threshold is an exploratory choice.

## Interpretation

Roots are independently bracketed on the continuous waveform between phase breakpoints. The jump discontinuity itself is not a root. Matching uses like polarity within five samples and one-to-one assignment. Filter delay is removed for association and included in reported displacement. The alternating policy scores both polarities, whereas rising-only methods score rising roots, so their event counts have different denominators. Startup anchors count as misses until a fresh decision exists. Held and missing durations and error use the interval from 200 ms to record end. Recovery is the first fresh result within 0.5 Hz of the instantaneous reference after onset; it does not require sustained recovery. Paired RMSE differences use common valid sample support against raw interpolation. For the subharmonic mixture the reported reference is the carrier frequency, and the physical fundamental is half that frequency.

At 10 kHz and 60 Hz, spacing returns approximately 40.05 Hz after the 80.1 Hz step. The alternating policy rejects the over-limit steady state and loses 238.2 ms of support. For the +91° jump it recovers in 19.9 ms in this run. The subharmonic case causes substantial invalidation. Inspect scores.csv for other worst cases and events.json for decisions. Phase discontinuities and corrupted samples can produce plausible false events. The fixed deterministic matrix is exploratory and has no independent holdout. Any new performance claim requires a separately frozen #221 holdout. No conformance claim follows.
