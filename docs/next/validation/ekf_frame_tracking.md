# EKF frame tracking diagnostic

`EKFFreqEstimator` uses a two-state phase/angular-frequency EKF with configurable
`q_omega` and measurement variance `r`. Its measurement Jacobian is a 1 by 2
row, its state is length 2, and its covariance is 2 by 2. The filter linearizes
the sinusoidal measurement at predicted phase and uses Joseph covariance
updates. The existing sample-wise estimator does not expose RoCoF. The tests
derive frame frequency and RoCoF from its phase output with the causal
`PhaseFrameTracker`; no scenario truth is passed into the estimator.

The analytic 60 Hz, +1 Hz/s ramp at 10 kHz gives frame RoCoF RMSE below
0.01 Hz/s in a clean steady segment. With a fresh seeded AWGN realization at
10 dB SNR, estimates remain finite and in the configured 40–80 Hz range; this
is a stability check, not a precision claim. In this realization, frame RoCoF
RMSE is about 0.056 Hz/s, so the clean ramp threshold is not established under
10 dB noise. The frame uses a 0.5 s trailing support and reports its midpoint;
its result arrives 0.25 s later. This is a local synthetic diagnostic and does
not establish performance across phases, amplitude variation, disturbances,
or other noise realizations. Parameters are fixed at the estimator defaults
for the accuracy checks and are not tuned to these outcomes.

Run `python -m pytest tests/unit/estimators/test_frame_tracking_ekf.py` for the
reproducible tests.
