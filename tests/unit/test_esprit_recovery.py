"""Fault injection and causal window checks for the unregistered ESPRIT diagnostic."""

import numpy as np
import pytest
from scipy import linalg
import scripts.esprit_recovery as er


def _tone(count, hz=59.3):
    return np.cos(2 * np.pi * hz * np.arange(count) / 10_000 + 0.37)


@pytest.mark.parametrize("count", [0, 166, 169])
def test_no_estimate_before_first_scheduled_window(count):
    output, events = er.replay(_tone(count), retry=True)
    assert output.shape == (count,) and np.isnan(output).all()
    assert events == []


@pytest.mark.parametrize("hz", [59.3, 65.75])
def test_clean_tone_uses_exact_causal_hankel_windows(monkeypatch, hz):
    voltage = _tone(197, hz)
    voltage.flags.writeable = False
    matrices = []
    decompose = er.decompose

    def record(matrix, driver):
        if driver == "gesdd":
            matrices.append(matrix.copy())
        return decompose(matrix, driver)

    monkeypatch.setattr(er, "decompose", record)
    output, events = er.replay(voltage, retry=True)
    assert [e["sample"] for e in events] == [169, 179, 189]
    assert output.shape == voltage.shape and np.isnan(output[:169]).all()
    np.testing.assert_allclose(output[169:], hz, rtol=0, atol=1e-8)
    offsets = np.add.outer(np.arange(83), np.arange(85))
    for event, matrix in zip(events, matrices, strict=True):
        expected = voltage[event["sample"] - 166 + offsets]
        np.testing.assert_array_equal(matrix, expected)


@pytest.mark.parametrize(
    "retry,secondary_fails,status,last_driver",
    [
        (False, False, "failed", "gesdd"),
        (True, True, "failed", "gesvd"),
        (True, False, "recovered", "gesvd"),
    ],
)
def test_failure_is_local_and_next_window_uses_primary(
    monkeypatch,
    retry,
    secondary_fails,
    status,
    last_driver,
):
    voltage = _tone(197)
    # Make the second estimate distinct so holding the first cannot pass as recovery.
    voltage[170:] = np.cos(2 * np.pi * 59.3 * np.arange(170, 197) / 10_000 + 0.80)
    calls = []

    def injected(matrix, driver):
        calls.append((driver, matrix.copy()))
        if len(calls) == 2 or (driver == "gesvd" and secondary_fails):
            raise np.linalg.LinAlgError("injected SVD nonconvergence")
        # Use one working solver for the control and fallback on every platform.
        return linalg.svd(matrix, full_matrices=False, lapack_driver="gesvd")

    monkeypatch.setattr(er, "decompose", injected)
    output, (first, second, third) = er.replay(voltage, retry=retry)
    drivers = ["gesdd", "gesdd"] + (["gesvd"] if retry else []) + ["gesdd"]
    assert [driver for driver, _ in calls] == drivers
    assert [e["sample"] for e in (first, second, third)] == [169, 179, 189]
    for event in (first, third):
        assert event["status"] == "primary" and event["stage"] == ""
        assert event["driver"] == "gesdd" and not event["primary_failed"]
    assert second["status"] == status and second["stage"] == "svd"
    assert second["driver"] == last_driver and second["primary_failed"]
    if retry:
        np.testing.assert_array_equal(calls[1][1], calls[2][1])
    np.testing.assert_allclose(output[169:179], 59.3, rtol=0, atol=1e-8)
    if status == "recovered":
        np.testing.assert_allclose(output[179:189], 60.08970635, rtol=0, atol=1e-7)
        assert second["relative_residual"] <= 1e-10
        assert second["projector_distance"] <= 1e-8
        assert second["frequency_check_hz"] <= 1e-7
    else:
        assert np.isnan(output[179:189]).all()
    np.testing.assert_allclose(output[189:], 61.54214365, rtol=0, atol=1e-7)


@pytest.fixture
def finite_solver_calls(monkeypatch):
    calls = []

    def checked(matrix, driver):
        assert np.isfinite(matrix).all()
        calls.append(driver)
        return linalg.svd(matrix, full_matrices=False, lapack_driver="gesvd")

    monkeypatch.setattr(er, "decompose", checked)
    return calls


@pytest.mark.parametrize(
    "bad,position,resume",
    [(np.nan, 172, 339), (np.inf, 173, 349), (-np.inf, 179, 349)],
)
def test_nonfinite_sample_invalidates_immediately_until_it_leaves_window(
    finite_solver_calls,
    bad,
    position,
    resume,
):
    voltage = _tone(resume + 1)
    voltage[position] = bad
    voltage[189] = 0.0  # A gate must not hide a contaminated window.
    output, events = er.replay(voltage, retry=True)
    assert [e["sample"] for e in events] == list(range(169, resume + 1, 10))
    assert finite_solver_calls == ["gesdd", "gesdd"]
    assert all(e["status"] == "failed" and e["stage"] == "input" for e in events[1:-1])
    np.testing.assert_allclose(output[169:position], 59.3, rtol=0, atol=1e-8)
    assert np.isnan(output[position:resume]).all()
    assert np.isfinite(output[resume])


def test_gate_holds_valid_estimate_but_cannot_create_one(finite_solver_calls):
    voltage = _tone(207)
    voltage[[169, 189, 199]] = [0, 1e-4, -1e-4]
    output, events = er.replay(voltage, retry=True)
    assert finite_solver_calls == ["gesdd"]
    assert [e["status"] for e in events] == ["gated", "primary", "gated", "gated"]
    assert all(events[i]["stage"] == "gate" for i in (0, 2, 3))
    assert np.isnan(output[:179]).all() and np.isfinite(output[179])
    np.testing.assert_array_equal(output[179:], output[179])


@pytest.mark.parametrize(
    "voltage,stage",
    [(np.ones(170), "rank"), (_tone(170, 90), "frequency")],
)
def test_degenerate_or_out_of_band_input_is_not_a_valid_estimate(voltage, stage):
    output, (event,) = er.replay(voltage, retry=True)
    assert event["status"] == "failed" and event["stage"] == stage
    assert np.isnan(output).all()


@pytest.mark.parametrize("missing", ["gesdd", "gesvd"])
def test_missing_backend_is_distinct_from_nonconvergence(monkeypatch, missing):
    calls = []

    def unavailable(matrix, driver):
        calls.append(driver)
        if driver == missing:
            raise ImportError("missing solver")
        raise np.linalg.LinAlgError("injected primary failure")

    monkeypatch.setattr(er, "decompose", unavailable)
    output, (event,) = er.replay(_tone(170), retry=True)
    assert calls == (["gesdd"] if missing == "gesdd" else ["gesdd", "gesvd"])
    assert event["driver"] == missing
    assert event["status"] == "failed" and event["stage"] == "backend"
    assert np.isnan(output).all()


def test_corrupt_fallback_fails_independent_reconstruction(monkeypatch):
    def corrupt(matrix, driver):
        if driver == "gesdd":
            raise np.linalg.LinAlgError("injected primary failure")
        u, s, vh = linalg.svd(matrix, full_matrices=False, lapack_driver="gesvd")
        return u, s, -vh

    monkeypatch.setattr(er, "decompose", corrupt)
    output, (event,) = er.replay(_tone(170), retry=True)
    assert event["status"] == "failed" and event["stage"] == "subspace"
    assert event["primary_failed"] and event["driver"] == "gesvd"
    assert event["relative_residual"] == pytest.approx(2)
    assert np.isnan(output).all()


@pytest.mark.parametrize(
    "bad",
    [np.zeros((170, 1)), np.arange(170), np.ma.array(_tone(170))],
)
def test_rejects_ambiguous_or_masked_channels(bad):
    with pytest.raises(ValueError):
        er.replay(bad, retry=True)


def test_invalid_decomposition_clears_previous_value_even_across_gate(monkeypatch):
    voltage = _tone(195)
    voltage[189] = 0
    drivers = []

    def nonfinite(matrix, driver):
        drivers.append(driver)
        u, s, vh = linalg.svd(matrix, full_matrices=False, lapack_driver="gesvd")
        if len(drivers) == 2:
            s[0] = np.nan
        return u, s, vh

    monkeypatch.setattr(er, "decompose", nonfinite)
    output, events = er.replay(voltage, retry=True)
    assert drivers == ["gesdd", "gesdd"]
    assert [e["status"] for e in events] == ["primary", "failed", "gated"]
    assert events[1]["stage"] == "svd"
    assert np.isfinite(output[178]) and np.isnan(output[179:]).all()


def test_pairing_preserves_failed_control_and_scores_only_common_samples(
    monkeypatch,
    tmp_path,
):
    class FailedControl:
        def estimate(self, t, v):
            raise ValueError("control unavailable")

    def injected(matrix, driver):
        if driver == "gesdd" and matrix[0, 0] == voltage[13]:
            raise np.linalg.LinAlgError("injected failure at sample 179")
        return linalg.svd(matrix, full_matrices=False, lapack_driver="gesvd")

    voltage = _tone(197)
    t = np.arange(197) / 10_000
    reference = np.full(197, 59.3)
    reference[179:189] += 1  # Nonzero error belongs only to the recovered interval.
    monkeypatch.setattr(er, "decompose", injected)
    summary, rows = er._record(
        t,
        voltage,
        reference,
        FailedControl,
        {},
        "test",
        tmp_path,
    )
    assert len(rows) == 6
    assert summary["methods"]["p03"]["failure"]
    assert summary["methods"]["retry"]["recovered"] == 1
    assert summary["methods"]["retry"]["available"]["n"] == 28
    assert summary["methods"]["retry"]["available"]["rmse_hz"] == pytest.approx(
        np.sqrt(10 / 28),
    )
    assert summary["p03_vs_retry"]["max_gap_hz"] is None
    assert summary["p03_vs_retry"]["candidate"]["n"] == 0
    paired = summary["primary_vs_retry"]
    assert paired["gained"] == 10 and paired["lost"] == 0
    assert paired["gained_metrics"]["n"] == 10
    assert paired["gained_metrics"]["rmse_hz"] == pytest.approx(1)
    assert paired["gained_metrics"]["peak_hz"] == pytest.approx(1)
    for method in ("original", "candidate"):
        assert paired[method]["n"] == 18
        assert paired[method]["rmse_hz"] < 1e-8
    with np.load(tmp_path / "test.npz", allow_pickle=False) as archive:
        assert np.isnan(archive["p03"]).all()
        assert np.isnan(archive["primary"][179:189]).all()
        assert np.isfinite(archive["retry"][179:189]).all()
