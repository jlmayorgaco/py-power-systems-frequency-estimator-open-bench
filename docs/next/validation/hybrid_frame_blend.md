# Calibrated frame-frequency blend

`blend_calibrated_frequencies` combines aligned frame estimates by inverse
variance. Each input carries a method-specific frequency variance calibrated at
a reference SNR and an SNR estimate for that frame. The code scales variance
as inverse linear SNR, normalizes reliability weights, excludes explicitly
invalid candidates, and rejects missing/non-positive calibration, duplicate
methods, non-finite values, or mismatched represented times. It returns the
weights and a nominal uncertainty whose formula assumes independent errors.
The helper does not blend phasors.

No locally validated per-method error variances or comparable frame SNR
measurements exist for FFT, PLL, and EKF in the repository. Therefore this
implementation requires external calibration values from callers and does not
claim the requested 5% mean frequency-error improvement. Shared signals can
make estimator errors correlated, in which case the reported nominal
uncertainty is optimistic; callers must validate covariance and performance
on independent paired data before using it as an uncertainty bound. The
synthetic unit tests verify weighting algebra, SNR response, invalid handling,
and alignment checks only.

Run `python -m pytest tests/unit/estimators/test_frame_tracking_hybrid.py` for
the focused test set.
