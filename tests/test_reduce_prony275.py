"""Check #275 accounting against short hand-computed dispatch ledgers."""

from types import SimpleNamespace

import numpy as np
import pytest
from scripts import paired_prony275 as paired, reduce_prony275 as reduce

from openfreqbench.application.panel_protocol import MODULES


def observation(name, block):
    n = 6001 if name == "short" else 8001
    t = np.arange(n) / 10_000
    v = np.full(n, float(name == "b"))
    return t, v, None, None


def test_interrupted_cache_short_records_and_block_boundary():
    cases = ["a", "short", "a2", "b", "a3"]
    rows = {f"{c}-{b:02}.npz": (1, 1.0) for b in range(2) for c in cases}
    original, grouped = (
        reduce.counts(rows, grouped=mode, cases=cases, blocks=2, generator=observation)
        for mode in (False, True)
    )
    # A B A | A B A reuses the last prefix across this synthetic boundary.
    # Short cases leave the cache untouched. Grouped jobs start from empty state.
    assert original["prefix_jobs"] == 5
    assert grouped["prefix_jobs"] == 4
    for item in (original, grouped):
        assert item["updates_without_cache"] == 2 * (4 * 767 + 567)
        n = 2 * (4 * 500 + 567) + item["prefix_jobs"] * 267
        assert item["updates"] == n
        assert item["logical_hankel_write_bytes"] == n * 166 * 168 * 8


def test_cache_is_local_to_a_process():
    cases = ["a", "a2"]
    rows = {"a-00.npz": (9, 0.1), "a2-00.npz": (10, 0.1)}
    kwargs = dict(cases=cases, blocks=1, generator=observation)
    assert reduce.counts(rows, grouped=False, **kwargs)["prefix_jobs"] == 2
    with pytest.raises(ValueError, match="one process"):
        reduce.counts(rows, grouped=True, **kwargs)


@pytest.mark.parametrize(
    "extra",
    ["", "a-00.npz,2,1", "b-00.npz,2,inf", "b-00.npz,0,1"],
)
def test_incomplete_duplicate_or_invalid_timings_are_rejected(tmp_path, extra):
    path = tmp_path / "timings.csv"
    path.write_text(
        "name,pid,prediction_prony\na-00.npz,2,1\n" + extra,
        encoding="ascii",
    )
    with pytest.raises(ValueError):
        reduce.load_times(path, cases=["a", "b"], blocks=1)


def test_paired_microbenchmark_checks_actual_outputs_and_clears_cache(monkeypatch):
    values = np.full((len(MODULES), 8001), 60.0)
    values[:, :339] = np.nan
    traces = {
        name: SimpleNamespace(
            predictions=values,
            time=np.arange(8001) / 10000,
            voltage=np.zeros(8001),
        )
        for name in paired.CASES
    }
    monkeypatch.setattr(paired.panel, "_classes", [(None, {})] * len(MODULES))
    monkeypatch.setattr(paired.panel, "_prefix", {"prony": "stale"})
    expected = values[paired.PRONY].copy()
    monkeypatch.setattr(paired.panel, "_predict", lambda *args: expected)
    assert paired.replay(0, traces, False)["order"] == list(paired.CASES)
    assert not paired.panel._prefix
    assert paired.replay(0, traces, True)["order"] == ["F25", "F27", "F26"]
    expected[339] = np.nan
    with pytest.raises(ValueError, match="disagreement"):
        paired.replay(0, traces, True)


def test_archived_timings_replay_with_the_same_payload_digest(tmp_path):
    import gzip

    payload = b"name,pid,prediction_prony\r\nF01-00.npz,42,1.5\r\n"
    path = tmp_path / "timings.csv"
    path.with_suffix(".csv.gz").write_bytes(gzip.compress(payload))
    assert reduce.payload(path) == payload
    assert reduce.load_times(path, cases=["F01"], blocks=1) == {"F01-00.npz": (42, 1.5)}


def test_reducer_rejects_wrong_budget_before_comparing_wall_times():
    with pytest.raises(ValueError, match="budgets"):
        reduce.combine({"workers": 12}, {"workers": 2}, None, None, None)


def test_compact_figure_requires_the_same_inputs(tmp_path):
    from scripts.plot_prony275 import load

    (tmp_path / "paired.json").write_text('{"baseline_sha256":"a"}', encoding="utf8")
    (tmp_path / "solver.json").write_text(
        '{"verified_inventory_sha256":"b"}',
        encoding="utf8",
    )
    with pytest.raises(ValueError, match="Different benchmark"):
        load(tmp_path)
