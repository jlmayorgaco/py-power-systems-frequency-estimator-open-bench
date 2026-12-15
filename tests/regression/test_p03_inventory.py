"""Regression checks for the portable P03 historical metric inventory."""

from copy import deepcopy
from pathlib import Path
import re

import yaml

PROFILE = Path(__file__).parents[2] / "docs" / "next" / "profiles" / "p03.yaml"


def _validate(profile: dict) -> None:
    metrics = profile["metrics"]
    ids = [metric["id"] for metric in metrics]
    keys = [metric["key"] for metric in metrics]
    if len(ids) != len(set(ids)) or len(keys) != len(set(keys)):
        raise ValueError("Metric IDs and keys must be unique")
    if len(metrics) != 36 or set(ids) != {f"m{number}" for number in range(1, 37)}:
        raise ValueError("Profile must define m1 through m36 exactly once")
    if any(
        not isinstance(metric.get("unit"), str) or not metric["unit"].strip()
        for metric in metrics
    ):
        raise ValueError("Every metric must declare a nonempty unit")
    if any(
        not metric.get(field)
        for metric in metrics
        for field in ("definition", "reference", "window", "reproduction_status")
    ):
        raise ValueError("Every metric must document interpretation fields")
    auxiliary = profile["auxiliary"]
    if len(auxiliary) != 1 or auxiliary[0]["key"] != "m5_trip_risk_resolution_s":
        raise ValueError("m5 resolution must remain an explicit auxiliary field")
    if auxiliary[0]["key"] in keys:
        raise ValueError("Auxiliary field must not alias a metric")


def _load_profile() -> dict:
    return yaml.safe_load(PROFILE.read_text(encoding="utf-8"))


def test_profile_preserves_all_historical_metric_names_and_caveats():
    profile = _load_profile()
    _validate(profile)
    metrics = {metric["id"]: metric for metric in profile["metrics"]}
    assert metrics["m9"]["key"] == "m9_rfe_max_hz_s"
    assert "99.5th percentile" in metrics["m9"]["definition"]
    assert metrics["m11"]["reproduction_status"] == "under_review"
    assert metrics["m12"]["reproduction_status"] == "under_review"
    assert all(
        metrics[f"m{n}"]["reproduction_status"] == "local_rule" for n in (15, 16, 17)
    )
    assert "censored" in metrics["m30"]["definition"]
    assert "round" in profile["rounding"]["m25_m26"]
    assert not re.search(r"C:[/\\]|/home/", profile["source"])


def test_duplicate_m9_is_rejected():
    profile = deepcopy(_load_profile())
    profile["metrics"].append(
        deepcopy(next(metric for metric in profile["metrics"] if metric["id"] == "m9")),
    )
    try:
        _validate(profile)
    except ValueError:
        pass
    else:
        raise AssertionError("Duplicate m9 must fail profile validation")


def test_empty_unit_is_rejected():
    profile = deepcopy(_load_profile())
    next(metric for metric in profile["metrics"] if metric["id"] == "m9")["unit"] = "  "
    try:
        _validate(profile)
    except ValueError:
        pass
    else:
        raise AssertionError("An empty unit must fail profile validation")
