# Window-corrected IpDFT frame diagnostic

`IpDftFrameEstimator` supports rectangular and Hann frames. The FFT peak
selects a coarse cell; a bounded continuous-frequency search refines it using
a weighted sinusoid model with a DC nuisance term. Applying the selected
window weights in the model accounts for each window's leakage response. The
frequency result is frame-valued and its support and availability timestamps
are returned explicitly. It does not estimate RoCoF.

At 10 kHz, the two noise-free tests use a 2,000-sample frame and an isolated
60.37 Hz tone. Both supported windows recover within 0.001 Hz. A Hann-window
three-bin parabolic FFT peak control has larger absolute error for the tested
off-bin tone. This evidence covers a single clean tone only. Nearby tones,
harmonics, noise, DC changes, and frequency variation within the frame can
change the bias; no performance claim is made for those cases.

Run `python -m pytest tests/unit/estimators/test_frame_tracking_ipdft.py` for
the focused test set.
