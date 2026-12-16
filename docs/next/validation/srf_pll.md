# SRF_PLL local tracking validation

`SRFPLLEstimator` is already registered as `SRF_PLL`. It is a single-phase
SOGI quadrature generator, synchronous-frame phase detector, configurable PI
loop, and phase integrator with anti-windup. It accepts `kp` and `ki` in its
configuration. Its local streaming output reports frequency, phase and peak
amplitude in `EstimatorOutput`.

The focused synthetic checks cover stable 45 Hz and 65 Hz input, both signs of
a 1 Hz step from 60 Hz, and a 2 Hz/s rising ramp at 10 kHz. The test tolerances
are tracking diagnostics for these clean generated signals, not an accuracy
claim for noisy, distorted, or physical PMU inputs. The estimator clamps its
frequency estimate to the `EstimatorSpec` valid range of 40–80 Hz; that clamp
alone does not establish stability outside the tested operating conditions.

`PhaseFrameTracker` in `openfreqbench.estimators.frame_tracking` adapts a
causal estimator phase stream to a PMU-like frame record. It reports complex
RMS phasor, frequency and RoCoF from a trailing quadratic phase fit. Availability
is the final sample of the window; represented time is its midpoint, so support
and availability age remain explicit. It converts the wrapped estimator's
peak per-unit amplitude to RMS volts using the supplied voltage base. It does
not receive signal truth. On the clean 2 Hz/s test ramp with a 0.5 s support
window, the local RoCoF estimate meets the diagnostic ±0.01 Hz/s tolerance.

These outputs are not standardized PMU results. The direct `SRF_PLL` output
still leaves `EstimatorOutput.rocof_hz_s` as NaN and has no complex phasor
field. The adapter empirically characterizes phase against a synthetic
cosine-reference phasor with error below 0.1 rad in the tested 60 Hz setup; it
does not correct phase or establish a general phase convention. Its polynomial
derivatives have a finite window response, and frames spanning a step mix both
sides of the event. No harmonic, noise, physical-device, or certification
claim follows from these clean signal checks.

Verification:

- `python -m pytest tests/unit/estimators/test_frame_tracking_srf_pll.py`
- `python -m pytest tests/unit/estimators/test_frame_tracking_adapter.py`


The `FrameTrackingEstimate.to_pmu_output()` adapter emits a finite vector
of frequency (Hz), real and imaginary RMS voltage (V), and, if available,
RoCoF (Hz/s). The represented midpoint is the packet timestamp. Measured
delivery is optional and cannot precede the last input sample. Invalid
frames remain unavailable and cannot be serialized as successful estimates.
