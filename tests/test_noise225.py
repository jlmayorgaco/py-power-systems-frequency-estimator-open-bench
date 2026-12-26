"""Negative and analytic checks for the locked noise experiment."""

import json
from pathlib import Path

import numpy as np
import pytest
from scripts.noise225 import noise_record, phase_draw, signal_record
from scripts.noise225_report import (
    collect,
    diagnostics,
    digest,
    validate_distribution,
    validate_pair,
    validate_seeds,
)

P = json.loads(Path("docs/next/protocols/noise225.json").read_text(encoding="utf8"))


def test_pair_and_split_reject_mismatch():
    with pytest.raises(ValueError, match="paired"):
        validate_pair(["a", "b"], ["a", "c"])
    with pytest.raises(ValueError, match="Duplicated"):
        validate_seeds({"calibration_seed": 1, "confirmation_seed": 1})


def test_no_hidden_record_normalization():
    for kind in P["kinds"]:
        x, a = noise_record(kind, 8001, [225100, 3], snr_db=40)
        y, b = noise_record(kind, 8001, [225100, 3], snr_db=30)
        np.testing.assert_allclose(y, x * np.sqrt(10), rtol=1e-12, atol=1e-15)
        np.testing.assert_array_equal(a, b)
        assert not np.isclose(np.mean(x * x), 0.5e-4, rtol=1e-8, atol=0)


def test_wrong_burst_distribution_rejected():
    validate_distribution(1, 0.01, 50, "clustered", P)
    with pytest.raises(ValueError, match="length"):
        validate_distribution(1, 0.01, 1, "clustered", P)
    with pytest.raises(ValueError, match="occupancy"):
        validate_distribution(1, 0.1, 50, "clustered", P)
    with pytest.raises(ValueError, match="power"):
        validate_distribution(2, 0.01, 50, "clustered", P)


def test_stationary_zero_pulses_retained():
    _, active = noise_record("clustered", 10, [225100, 1])
    assert not active.any()
    x, _ = noise_record("clustered", 10, [225100, 1])
    assert np.any(x != 0)


@pytest.mark.parametrize(
    ("sample", "included"),
    [(3000, False), (3001, True), (3200, True), (3201, False)],
)
def test_onset_occupancy_uses_open_left_closed_right_boundaries(sample, included):
    active = np.zeros(8001, dtype=bool)
    active[sample] = True
    result = diagnostics(active.astype(float), active, np.ones(8001), 40)
    assert result["onset_any"] is included
    assert result["onset_active_fraction"] == int(included) / 200


def test_sparse_confirmation_block_20_excludes_the_event_sample():
    seed = [P["confirmation_seed"], 20]
    noise, active = noise_record("sparse", 8001, seed)
    assert active[3000] and not active[3200]
    assert np.count_nonzero(active[3001:3201]) == 2
    result = diagnostics(noise, active, np.ones(8001), 40)
    assert result["onset_any"] and result["onset_active_fraction"] == 2 / 200


def test_stress_occupancy_and_pairing_follow_the_injected_record():
    # One block per quadrant and all four offsets. No other noise arms are needed.
    p = P | dict(blocks=4, severities=["composite"], kinds=["gaussian"], snr_db=[40])
    trials, diagnostics_table = collect(p, "confirmation")
    stress = diagnostics_table[diagnostics_table.kind == "locked"]
    assert len(stress) == 16
    for block in range(4):
        seed = [P["confirmation_seed"], block]
        phase = phase_draw(seed)
        jitter = (phase + np.pi) % (np.pi / 2) - np.pi / 4
        injected = block * np.pi / 2 + jitter
        clean, _ = signal_record("composite", injected)
        gaussian, _ = noise_record("gaussian", 8001, seed)
        rows = trials[trials.block == block]
        assert set(rows[rows.kind == "gaussian"].pairing) == {
            digest([*seed, phase]),
        }
        assert set(rows[rows.kind == "locked"].pairing) == {
            digest([*seed, injected]),
        }
        for offset, count in ((-10, 0), (0, 49), (10, 50), (20, 1)):
            (row,) = stress[
                (stress.block == block) & (stress.offset == offset)
            ].itertuples()
            assert row.onset_active_fraction == count / 200
            assert row.onset_any == bool(count)
            noise = np.sqrt(0.2) * gaussian
            start = 3000 + offset * 10
            noise[start : start + 50] += np.sqrt(0.8 * 0.5e-4 / 0.01)
            assert row.input_sha256 == digest(clean + noise)
