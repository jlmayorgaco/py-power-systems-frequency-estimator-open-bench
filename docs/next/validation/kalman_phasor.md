# Four-state Kalman phasor tracker

`KalmanPhasorTracker` estimates the complex envelope state
`[real, imag, d_real, d_imag]` with a discrete constant-derivative transition,
continuous white-acceleration process covariance, and real-voltage measurement
projection on the nominal carrier. Measurement variance and acceleration
spectral density are configurable. It reports an RMS synchronous phasor and
frequency from `imag(conj(c) * c_dot) / (2 pi |c|^2)`; RoCoF is not provided.

The deterministic tests use 10 kHz sampling, 0.01 V² measurement variance,
acceleration spectral density 100 in the model's units, and a 200 frame/s
report cadence. A clean 60 Hz tone has TVE below 1% after startup. For a
phase-continuous +1 Hz frequency step, phasor TVE falls below 1% within three
60 Hz cycles, and the final frequency error at that checkpoint is below
0.05 Hz. These are synthetic model checks, not field or noise-robustness
claims. The recovery result depends on the configured process model and
report cadence; application-specific tuning and validation remain necessary.

Run `python -m pytest tests/unit/estimators/test_frame_tracking_kf.py` for the
focused test set.
