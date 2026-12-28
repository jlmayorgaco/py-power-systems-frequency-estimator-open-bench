"""Value each estimator uses when a recipe leaves a ``*_policy`` key out.

The estimators resolve these inside ``reset()``; none is in
``default_config()``. ``tests/unit/test_policy_identity.py`` compares this table
with the estimator sources.
"""

from __future__ import annotations

from typing import Any

from openfreqbench.core.config_models import EstimatorCfg
from openfreqbench.estimators.registry import EstimatorRegistry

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


def validate_estimator_entries(entries: list[EstimatorCfg]) -> None:
    """Check recipe keys before writing or invalidating a previous result."""
    ids = [entry.id for entry in entries]
    if len(set(ids)) != len(ids):
        raise ValueError("Estimator IDs must be unique. Use one recipe per variant.")
    for entry in entries:
        if not entry.params:
            continue
        defaults = EstimatorRegistry.get(entry.id).default_config()
        policies = {key for name, key in ESTIMATOR_POLICY_DEFAULTS if name == entry.id}
        # Some opt-in settings deliberately do not enter default_config().
        allowed = set(defaults) | policies | {"nominal_hz"}
        if "floor_policy" in policies:
            allowed.add("initial_hz")
        if entry.id == "RDFT":
            allowed.add("nominal_cycles")
        unknown = sorted(entry.params.keys() - allowed)
        if unknown:
            raise ValueError(
                f"Estimator {entry.id!r} has unknown parameter(s): "
                + ", ".join(unknown),
            )
        if policies.intersection(entry.params):
            # Let the estimator validate values, including combinations of policies.
            EstimatorRegistry.build(entry.id, entry.params)


def resolved_estimator_settings(entry: EstimatorCfg) -> dict[str, Any]:
    """Return the effective estimator config, including implicit policy defaults.

    Keep this scoped to one estimator so changing a default does not invalidate
    unrelated completed pairs. Explicit recipe values override both config and
    policy defaults.
    """
    settings = dict(EstimatorRegistry.get(entry.id).default_config())
    settings.update(entry.params)
    for (name, key), default in ESTIMATOR_POLICY_DEFAULTS.items():
        if name == entry.id:
            settings.setdefault(key, default)
    return settings
