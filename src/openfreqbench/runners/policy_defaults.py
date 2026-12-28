"""Value each estimator uses when a recipe leaves a ``*_policy`` key out.

The estimators resolve these inside ``reset()``; none is in
``default_config()``. ``tests/unit/test_policy_identity.py`` compares this table
with the estimator sources.
"""

from __future__ import annotations

ESTIMATOR_POLICY_DEFAULTS: dict[tuple[str, str], str] = {
    ("Adaptive_EKF", "amplitude_policy"): "legacy-v1",
    ("Adaptive_EKF", "floor_policy"): "legacy-v1",
    ("CKF", "amplitude_policy"): "legacy-v1",
    ("CKF", "floor_policy"): "legacy-v1",
    ("DSOGI_FLL", "adaptation_policy"): "legacy-v1",
    ("EKF_Freq", "amplitude_policy"): "legacy-v1",
    ("EKF_Freq", "floor_policy"): "legacy-v1",
    ("EPLL", "capture_policy"): "legacy-v1",
    ("FFTPeak", "interpolation_policy"): "parabolic-magnitude-v1",
    ("FFTPeak", "validity_policy"): "legacy-v1",
    ("Hilbert_IF", "robust_policy"): "legacy",
    ("IpDFT", "interpolation_policy"): "legacy-v1",
    ("IpDFT", "validity_policy"): "legacy-v1",
    ("RAEKF", "amplitude_policy"): "legacy-v1",
    ("RAEKF", "floor_policy"): "legacy-v1",
    ("RDFT", "validity_policy"): "legacy-v1",
    ("RDFT", "window_policy"): "legacy-v1",
    ("RLS", "covariance_policy"): "legacy-v1",
    ("RLS", "startup_policy"): "padded-v1",
    ("SOGI_FLL", "adaptation_policy"): "legacy-v1",
    ("UKF", "amplitude_policy"): "legacy-v1",
    ("UKF", "floor_policy"): "legacy-v1",
    ("WLS", "criterion_policy"): "periodogram-v1",
    ("WLS", "validity_policy"): "legacy-v1",
    ("ZeroCrossing", "validity_policy"): "legacy-v1",
}
