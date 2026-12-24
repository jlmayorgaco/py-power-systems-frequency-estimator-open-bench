from __future__ import annotations

import numpy as np
from scripts.bench275 import ends, equivalent, interleaved, summary


def test_causal_frame_cadence_matches_full_f34_count() -> None:
    assert list(ends(8001))[:3] == [339, 349, 359]
    assert len(ends(8001)) == 767
    assert len(ends(6001)) == 567


def test_interleaving_rotates_and_reverses_order() -> None:
    rows = interleaved(5, ("svd", "gram-eigh"))
    assert rows[:4] == [(0, "svd"), (0, "gram-eigh"), (1, "gram-eigh"), (1, "svd")]


def test_equivalence_rejects_mask_drift_even_when_values_match() -> None:
    reference = (np.array([np.nan, 60.0]), np.array([0.0, 1.0]))
    candidate = (np.array([61.0, 60.0]), np.array([0.0, 1.0]))
    result = equivalent(reference, candidate)
    assert result["matching_frequency_mask"] is False
    assert result["matches"] is False


def test_equivalence_rejects_nan_to_infinity() -> None:
    reference = (np.array([np.nan, 60.0]), np.array([0.0, 1.0]))
    candidate = (np.array([np.inf, 60.0]), np.array([0.0, 1.0]))
    assert equivalent(reference, candidate)["matches"] is False


def test_summary_reports_all_repetitions() -> None:
    result = summary([{"seconds": 1.0}, {"seconds": 2.0}, {"seconds": 3.0}])
    assert result == {"n": 3, "median_s": 2.0, "min_s": 1.0, "max_s": 3.0}


def test_instrumented_worker_records_real_calls_and_restores_libraries():
    from scripts.bench275 import _worker, serialization

    voltage = np.cos(2 * np.pi * 60 * np.arange(350) / 10000)
    old = (np.empty, np.array, np.linalg.svd)
    row = _worker((voltage, "svd", 1))
    assert old == (np.empty, np.array, np.linalg.svd)
    assert row["diagnostics"]["solver_calls"]["svd"] == 2
    assert row["diagnostics"]["hankel_logical_write_bytes"] == 2 * 166 * 168 * 8
    assert serialization([row])["bytes"] > voltage.nbytes
    assert np.isfinite(row["frequency"]).sum() == 11


def test_timed_slice_straddles_event_and_preserves_full_window_history():
    from scripts.bench275 import FIRST_END, event_window

    v = np.arange(8001)
    cut, ref, first = event_window(v, -v, 64)
    assert first == 2689 and cut[-1] == 3328
    assert [cut[i] for i in ends(len(cut))] == list(range(2689, 3320, 10))
    assert cut[FIRST_END - 332] == first - 332
    assert np.array_equal(ref, -cut[FIRST_END:])
