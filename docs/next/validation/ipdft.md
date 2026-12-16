# IpDFT block availability contract

The local `f2_window.IpDFTEstimator` uses a Hann window with length `W = window_size` and frame hop `H = max(1, W // 2)`. A frame starting at sample `s` consumes `[s, s + W)`, so its result is first available at sample `s + W - 1`, time `(s + W - 1) / fs`. Frames are anchored at sample zero and then advanced by `H`. The result is held until the next completed frame.

`update(voltage, timestamp)` is stateful and causal. It returns `valid=False` until the first complete frame and only updates the held estimate at completed frame ends. The output is associated with the current input timestamp; the implementation does not access samples after it. Arbitrary call partitions preserve the same state and output sequence. `run_with_mask(v)` returns estimate and validity arrays on the input grid. Its first `W - 1` samples are invalid; a trace shorter than `W` has no valid estimates.

`run(v)` remains as a compatibility API returning frequency values only. It cannot communicate availability and must not be used alone for score calculation; use `run_with_mask` or call `update` and preserve each `EstimatorOutput.valid`. A consumer that cannot carry this mask must reject the scalar-only result instead of treating nominal startup fill as a measurement.

The tested temporal contract is separate from accuracy. A valid output is causal and timely at its frame end, but the frequency estimate still represents a windowed estimate and has finite resolution. Tests compare chunk partitions, check first validity at `W - 1`, probe changes confined to future samples, and verify that output changes occur only on the declared frame cadence. The scalar `update` path is supported with its mask; no centered or future-looking route is declared.

No future-sample budget is consumed (`future_samples = 0`); startup availability delay is `W - 1` samples, and cadence is `H` samples after first availability. Neither availability nor this contract establishes a deadline without a separately declared deadline policy.
