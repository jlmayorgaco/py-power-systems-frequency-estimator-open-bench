# TFT temporal support

The local TFT uses a sliding sample buffer of length `N = window_size`; after startup it recomputes every `H = max(1, N // 2)` input samples. For an update reported at input index `i`, the exact input support is `[i - N + 1, i]`. The first valid value appears at `i = N - 1`; later update indices are `N - 1 + kH`. The update API returns an `EstimatorOutput.valid` mask, with nominal startup fill invalid.

The implementation's Taylor coordinate is centered within each frame, so the fitted local phasor/frequency is centered at `(start + end) / 2`. The estimator becomes available at the frame's last input sample `end`. These are separate times. The streaming API consumes no samples after its report/availability index, but a caller that relabels the centered estimate as available at the center would claim future support of `end - center` samples. Preserve availability at the final sample and represent the center time separately if needed.

For a sample rate `fs`, initial availability from the trace origin is `(N - 1) / fs` seconds. The centered-fit age at availability is approximately `(N - 1) / (2fs)` seconds, with the exact half-sample determined by even/odd `N`. A declared deadline budget must include the desired representation time and any delivery policy. Exclude a configuration when its declared support/age exceeds that supplied budget; no general or normative budget is assigned here.

Frames that contain a known frequency step straddle both sides of the event until their support moves past it. Their estimates are valid at frame end but reflect a mixed support window, so the near-boundary response is a window response, not an instantaneous step measurement. Stationary accuracy and causal support are reported separately.

`run()` returns values without a validity mask. Use sequential `update()` outputs when retaining per-sample validity. `latency_type="causal"` is consistent with the availability index, not with retimestamping each centered fit to its center. A centered timestamp presented as zero-lookahead is rejected by the regression counterexample.
