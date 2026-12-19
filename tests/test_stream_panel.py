"""Independent contracts for input identity, pairing, and supported deliveries."""

import numpy as np
import pytest
from scripts import stream_panel as panel
from scripts.tkeo_study import centered, verify

from openfreqbench.application.panel_protocol import MODULES, file_sha
from openfreqbench.application.panel_signals import array_hash, generate


def test_archive_is_bound_to_inputs_and_method(tmp_path):
    t, v, ref, _ = generate("F01", 0)
    values = np.zeros((len(MODULES), len(t)))
    values[MODULES.index("tkeo")] = 61
    path = tmp_path / "F01-00.npz"

    def write(raw):
        np.savez(
            path,
            time=t,
            voltage=raw,
            reference=ref,
            protocol=panel.PROFILE,
            input_sha256=array_hash(v),
            predictions=values,
            failures=[""] * 16,
            case="F01",
            block=0,
        )
        path.with_suffix(".sha256").write_text(panel.PROFILE + " " + file_sha(path))

    write(v)
    *_, out = panel.checked_input(tmp_path, "F01", 0, "tkeo")
    np.testing.assert_array_equal(out, 61)
    write(v + 1)
    with pytest.raises(AssertionError):
        panel.checked_input(tmp_path, "F01", 0, "tkeo")
    path.write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="Unverified"):
        panel.checked_input(tmp_path, "F01", 0, "tkeo")


def test_holds_count_even_when_the_number_does_not_change():
    updates = np.zeros(panel.LENGTH, dtype=bool)
    updates[panel.EVENT + 3] = True
    valid = np.maximum.accumulate(updates)
    hz = np.full(panel.LENGTH, 60.0)
    row = panel.score("test", 0, "id", hz, {"held": panel.Output(hz, valid, updates)})[
        0
    ]
    assert row["held"] == 4997 and row["fresh_n"] == 1
    assert row["uninitialized"] == 2 and row["max_age_ms"] == 499.7
    assert row["missing_ms"] == 0.2 and row["fresh_missing_ms"] == 499.9
    assert row["rmse_hz"] == 0


def test_one_lost_interval_can_withhold_the_entire_effect(tmp_path, monkeypatch):
    monkeypatch.setattr(panel, "BLOCKS", 2)
    monkeypatch.setattr(panel, "PRIMARY", ("F01",))
    ref = np.full(panel.LENGTH, 60.0)
    valid = np.ones(panel.LENGTH, dtype=bool)
    valid[-250:] = False
    accepted = panel.Output(ref, valid)
    methods = {"first": accepted, "second": panel.Output(ref + 1, np.ones_like(valid))}
    rows = panel.score("F01", 0, "a", ref, methods)
    assert rows[0]["paired_rmse_hz"] == 0 and rows[1]["paired_rmse_hz"] == 1
    valid[-251] = False
    rows.extend(panel.score("F01", 1, "b", ref, methods))
    assert rows[-1]["paired_rmse_hz"] is None
    assert not panel.summarize(rows, tuple(methods), tmp_path)["paired_eligible"]
    with pytest.raises(ValueError):
        panel.summarize(rows + rows[:1], tuple(methods), tmp_path)


def test_centered_hold_and_backward_reference_are_distinct():
    v = np.zeros(400)
    stream = centered(v)
    assert not stream.fresh.any()
    assert stream.valid[170:].all()
    hz, valid, codes = verify(v, np.full(400, 60.0), (1, 2, 3, 4, 64, 257, 0))
    assert np.all(hz == 60) and not valid.any() and np.all(codes[3:] == 2)
    with pytest.raises(AssertionError):
        verify(v, hz + 1, (1,))
