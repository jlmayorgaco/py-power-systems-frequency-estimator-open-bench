# Taylor-Fourier frame estimator

`TaylorFourierFrameEstimator` is a separate causal frame estimator with a
configurable Taylor order from 0 through 3. It fits a polynomial complex
envelope around each frame midpoint at a fixed nominal carrier. Optional
harmonic components are fitted as nuisance envelopes so they do not bias the
fundamental fit. The first and second derivatives of the fitted fundamental
envelope provide frame frequency and RoCoF. The estimator reports an RMS
phasor and makes availability time distinct from represented midpoint time.

At 10 kHz, order 3, a 30 ms frame, and noise-free signals, the synthetic step
and chirp tests have frequency RMSE below 1e-3 Hz with fitted harmonic
distortion. The chirp RoCoF RMSE is below 5e-3 Hz/s. A local runtime check
requires less than 2 ms per frame on the test host; this is not a portable
real-time guarantee. Results cover only these analytic cases. The short frame
supports the numerical tolerance but does not establish comparable accuracy
under noise, frequency offsets beyond the tested 1 Hz step, or events inside a
frame. Frames overlapping transients represent an average and must be
interpreted with support timestamps.

Run `python -m pytest tests/unit/estimators/test_frame_tracking_tf.py` for the
focused test set.
