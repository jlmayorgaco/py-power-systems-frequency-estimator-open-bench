"""Negative controls for the paired #244 timing and scientific gate."""

from copy import deepcopy
from importlib import import_module

import numpy as np
import pytest

pytest.importorskip("numba")
report244 = import_module("scripts.report244")
check = import_module("scripts.subspace_pairs244").check


def test_same_timing_inventory_cannot_stand_in_for_a_backend():
    control = dict(name="paired-filters-233-v1", library_sha256="verified")
    ref = dict(
        runtime=dict(optional_backend=control),
        workers=12,
        baseline_sha256="base",
        protocol="x",
        historical_failures=2,
        timings_sha256="csv",
        audited_timings_sha256="csv",
    )
    optimized = deepcopy(ref)
    optimized["runtime"]["optional_backend"] = dict(
        name="guarded-subspace-244-v1",
        kernels=deepcopy(control),
        reasons=list(report244.REASONS),
    )
    report244.paired(ref, optimized)
    for key, value in (
        ("runtime", ref["runtime"]),
        ("workers", 1),
        ("timings_sha256", "different"),
        ("baseline_sha256", "another"),
        ("historical_failures", 0),
    ):
        with pytest.raises(ValueError, match="isolate"):
            report244.paired(ref, {**optimized, key: value})
    optimized["runtime"]["optional_backend"]["kernels"]["library_sha256"] = "changed"
    with pytest.raises(ValueError, match="isolate"):
        report244.paired(ref, optimized)


def test_warmup_and_threaded_trials_reject_changed_support():
    y = np.array([np.nan, 60.0, 60.0])
    assert check(y, y) == 0
    for x in (np.nan_to_num(y), y[:-1], y + 1e-7, np.array([np.nan, 60.0, np.inf])):
        with pytest.raises(ValueError, match="Prediction"):
            check(x, y)


def test_update_manifest_is_complete_and_content_bound(tmp_path):
    with pytest.raises(ValueError, match="Incomplete"):
        report244.updates(tmp_path, {"update_files": {}})
    (tmp_path / "updates-00.json").write_text("{}")
    with pytest.raises(ValueError, match="changed"):
        report244.updates(
            tmp_path,
            {"update_files": {str(b): "a" * 64 for b in range(60)}},
        )
