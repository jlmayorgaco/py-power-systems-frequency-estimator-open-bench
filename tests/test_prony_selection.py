"""Tests for the isolated 251-v1 selector experiment."""

import numpy as np
import pytest
from scripts.prony_selection import FS, metrics, select, signal, stream
from threadpoolctl import threadpool_limits


@pytest.fixture(autouse=True)
def single_thread():
    with threadpool_limits(limits=1):
        yield


def test_sag_reproduction():
    from openfreqbench.application.control_audit import fixture

    _, x = fixture("sag")
    result = select(x[1737:2070])
    assert result["radius_hz"] == pytest.approx(110.723873, abs=1e-6)
    assert result["energy_hz"] == pytest.approx(59.953446, abs=1e-6)
    assert len(result["poles"]) == result["rank"]


@pytest.mark.parametrize(
    "case",
    ["tone", "near_rank", "damped", "step", "harmonic", "interharmonic", "absent"],
)
def test_fixtures_and_ledger(case):
    _, x, ref = signal(case, 25131)
    result = select(x[2000:2333])
    if case == "absent":
        assert result["energy_hz"] is None
        assert np.isnan(ref).all()
    else:
        assert np.isfinite(ref).all()
        assert result["energy_hz"] is not None
    for pole in result["poles"]:
        assert "reason" in pole
        if pole["reason"] == "eligible":
            assert pole["pair"] is not None
            assert pole["pair_power"] >= 0


def test_tone_and_rank():
    t = np.arange(333) / FS
    x = np.cos(2 * np.pi * 59.7 * t)
    result = select(x)
    assert result["rank"] == 2
    assert result["energy_hz"] == pytest.approx(59.7, abs=1e-6)
    assert select(x + 1e-7 * np.cos(2 * np.pi * 93 * t))["rank"] == 2
    with pytest.raises(ValueError):
        select(np.array([np.nan] * 333))


def test_stream_masks_and_metrics():
    _, x, ref = signal("tone", 25131)
    out, updates = stream(x[:370])
    assert np.isnan(out[:332]).all()
    assert list(updates) == [332, 342, 352, 362]
    assert np.all(out[332:342] == out[332])
    m = metrics(out[:, 1], ref[:370])
    assert m["valid"] == 38
    assert m["error_exceedance_1hz"] == 0
    assert metrics(np.full(2, np.nan), np.ones(2))["p95_hz"] is None


def test_out_of_band_only():
    t = np.arange(333) / FS
    result = select(np.cos(2 * np.pi * 250 * t))
    assert result["energy_hz"] is None
    assert result["radius_hz"] is None
    assert all(p["reason"] == "outside_positive_band" for p in result["poles"])


def test_confusion_is_component_based():
    from scripts.prony_selection import confusion

    result = confusion(
        np.array([60.0, 82.0, np.nan]),
        np.array([60.0, 60.0, 60.0]),
        np.array([83.0, 83.0, 83.0]),
    )
    assert result == dict(confusion_slots=2, confusion_rate=0.5)
    assert confusion(np.array([60.0]), np.array([60.0]), None)["confusion_rate"] is None


def test_failed_fit_is_neither_fresh_nor_held():
    from scripts.prony_selection import delivery_masks

    y, schedule = stream(np.zeros(370))
    masks = delivery_masks(y, schedule)
    assert masks["scheduled"].sum() == 4
    assert not masks["update_mask"].any()
    assert not masks["held_mask"].any()
    y[342:352, 0] = 60.0
    masks = delivery_masks(y, schedule)
    assert masks["update_mask"].sum() == 1
    assert masks["held_mask"].sum() == 9
    np.testing.assert_array_equal(
        masks["update_mask"] | masks["held_mask"],
        np.isfinite(y),
    )


@pytest.mark.parametrize("frame", [np.ma.masked_all(333), np.ones(333, dtype=complex)])
def test_invalid_frame_is_not_silently_coerced(frame):
    with pytest.raises(ValueError):
        select(frame)


def test_tie_break_and_dominant_competitor():
    t = np.arange(333) / FS
    fundamental = np.cos(2 * np.pi * 60 * t)
    competitor = np.cos(2 * np.pi * 83 * t)
    assert select(fundamental + competitor)["energy_hz"] == pytest.approx(60)
    assert select(fundamental + 1.25 * competitor)["energy_hz"] == pytest.approx(83)


def test_extreme_growth_preserves_finite_rejected_poles():
    frame = 10.0 ** np.arange(-332.0, 1.0)
    with np.errstate(over="raise", invalid="raise"):
        result = select(frame)
    assert result["energy_hz"] is None
    assert all(np.isfinite(p["power"]) for p in result["poles"])
