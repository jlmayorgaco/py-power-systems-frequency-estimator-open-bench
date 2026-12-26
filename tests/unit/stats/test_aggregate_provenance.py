"""Unit tests for aggregate_monte_carlo provenance (OFB-030)."""

from __future__ import annotations

from openfreqbench.core.seed_schedule import SeedSchedule
from openfreqbench.stats.aggregate import aggregate_monte_carlo


def _make_runs(n: int) -> list[dict]:
    return [{"RMSE_HZ": {"value": 0.001 * (i + 1)}} for i in range(n)]


# ── _provenance key present ────────────────────────────────────────────────────


def test_provenance_key_present():
    agg = aggregate_monte_carlo(_make_runs(10))
    assert "_provenance" in agg


def test_provenance_n_runs_completed():
    runs = _make_runs(15)
    agg = aggregate_monte_carlo(runs)
    assert agg["_provenance"]["n_runs_completed"] == 15


def test_provenance_n_runs_attempted_defaults_to_completed():
    runs = _make_runs(10)
    agg = aggregate_monte_carlo(runs)
    assert agg["_provenance"]["n_runs_attempted"] == 10


def test_provenance_n_runs_attempted_explicit():
    runs = _make_runs(8)
    agg = aggregate_monte_carlo(runs, n_runs_attempted=10)
    assert agg["_provenance"]["n_runs_attempted"] == 10
    assert agg["_provenance"]["n_runs_failed"] == 2


def test_provenance_n_runs_failed_zero_when_no_failures():
    runs = _make_runs(10)
    agg = aggregate_monte_carlo(runs, n_runs_attempted=10)
    assert agg["_provenance"]["n_runs_failed"] == 0


def test_provenance_seeds_none_when_not_provided():
    agg = aggregate_monte_carlo(_make_runs(5))
    assert agg["_provenance"]["seeds"] is None
    assert agg["_provenance"]["seed_hash"] is None


def test_provenance_seeds_stored():
    seeds = [1001, 2002, 3003]
    agg = aggregate_monte_carlo(_make_runs(3), seeds=seeds)
    assert agg["_provenance"]["seeds"] == seeds


def test_provenance_seed_hash_present():
    seeds = [10, 20, 30]
    agg = aggregate_monte_carlo(_make_runs(3), seeds=seeds)
    assert isinstance(agg["_provenance"]["seed_hash"], str)
    assert len(agg["_provenance"]["seed_hash"]) == 16


def test_provenance_seed_hash_reproducible():
    seeds = [100, 200, 300]
    a1 = aggregate_monte_carlo(_make_runs(3), seeds=seeds)
    a2 = aggregate_monte_carlo(_make_runs(3), seeds=seeds)
    assert a1["_provenance"]["seed_hash"] == a2["_provenance"]["seed_hash"]


def test_provenance_stats_version():
    agg = aggregate_monte_carlo(_make_runs(5))
    assert isinstance(agg["_provenance"]["stats_version"], str)
    assert agg["_provenance"]["stats_version"] != ""


def test_dynamic_window_rule_is_preserved_in_aggregate_provenance():
    runs = _make_runs(2)
    for run in runs:
        run["DYN_RMSE_HZ"] = {
            "value": 1.0,
            "meta": {"window_rule": "event-intersection-after-warmup-v1"},
        }

    agg = aggregate_monte_carlo(runs)

    assert (
        agg["_provenance"]["dynamic_window_rule"]
        == "event-intersection-after-warmup-v1"
    )


def test_mixed_dynamic_window_rules_are_not_claimed_as_one_rule():
    tagged = {
        "DYN_RMSE_HZ": {
            "value": 1.0,
            "meta": {"window_rule": "event-intersection-after-warmup-v1"},
        },
    }
    untagged = {"DYN_RMSE_HZ": {"value": 2.0}}

    for runs in ([tagged, untagged], [untagged, tagged]):
        agg = aggregate_monte_carlo(runs)
        assert "dynamic_window_rule" not in agg["_provenance"]


def test_provenance_with_seed_schedule():
    """SeedSchedule and aggregate_monte_carlo provenance integrate correctly."""
    schedule = SeedSchedule(master_seed=77, n=5)
    seeds = schedule.seeds()
    runs = _make_runs(5)
    agg = aggregate_monte_carlo(runs, seeds=seeds, n_runs_attempted=5)
    prov = agg["_provenance"]
    assert prov["n_runs_completed"] == 5
    assert prov["n_runs_failed"] == 0
    assert prov["seeds"] == seeds
    # Hash from aggregate must match SeedSchedule's own hash
    assert prov["seed_hash"] == schedule.seed_hash()


def test_provenance_does_not_affect_metric_keys():
    """The _provenance key must not interfere with real metric stat blocks."""
    agg = aggregate_monte_carlo(_make_runs(5))
    assert "RMSE_HZ" in agg
    assert "mean" in agg["RMSE_HZ"]
