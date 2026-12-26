from __future__ import annotations

import numpy as np
from web.panel import hot233


class _Prony:
    nominal_f = 1.0
    order = 2
    n_cycles = 4.0
    execution_stride = 3

    def reset(self):
        self.H_buffer = np.zeros((2, 3))
        self.f_out = np.nan
        self.samples_seen = 0


class _Esprit:
    nominal_f = 1.0
    n_cycles = 4.0
    execution_stride = 3
    dt = 1.0

    def _update_window_geometry(self):
        self.N = 4
        self.L = 2
        self.M = 3

    def reset(self):
        self.buffer = np.zeros(4)
        self.H_buffer = np.zeros((2, 3))
        self.f_out = np.nan
        self.samples_seen = 0


class _Koopman:
    nominal_f = 1.0
    n_cycles = 4.0
    dt = 1.0

    def reset(self):
        self.N = 4
        self.buffer = np.zeros(4)
        self.f_out = np.nan
        self._step_counter = 0


def _fake_result(buffer, *_args):
    # The core result fingerprints the complete rolling window.
    return float(buffer[-1] + buffer[0]), 1.0


def _fake_esprit(buffer, H, _dt):
    H[:] = 0.0
    return 60.0 + float(buffer[-1] + buffer[0]) / 100.0


def _fake_koopman(buffer, _dt):
    return 60.0 + float(buffer[-1] + buffer[0]) / 100.0


def test_slice_windows_and_startup_hold(monkeypatch):
    monkeypatch.setattr(hot233, "_prony_core", _fake_result)
    monkeypatch.setattr(hot233, "_esprit_core", _fake_esprit)
    monkeypatch.setattr(hot233, "_koopman_core", _fake_koopman)
    t = np.arange(31, dtype=float)
    v = np.arange(31, dtype=float) + 1

    p = hot233.estimate("prony", _Prony(), t, v)
    # Prony clamps its window to ten samples; sample 9 is the first full window.
    assert np.isnan(p[:11]).all()
    assert p[11] == v[2] + v[11]
    assert p[12] == p[11]
    assert p[14] == v[5] + v[14]

    e = hot233.estimate("esprit", _Esprit(), t, v)
    assert np.isnan(e[:5]).all()
    assert e[5] == 60.0 + (v[2] + v[5]) / 100.0
    assert e[6] == e[5]

    k = hot233.estimate("koopman", _Koopman(), t, v)
    assert k[0] == 60.0 + v[0] / 100.0
    assert k[9] == k[0]
    assert k[10] == 60.0 + (v[7] + v[10]) / 100.0


def test_prefix_reuse_requires_exact_clock_and_input(monkeypatch):
    hot233.clear_cache()
    calls = []

    def core(buffer, H, dt, L, order):
        calls.append(1)
        return _fake_result(buffer, H, dt, L, order)

    monkeypatch.setattr(hot233, "_prony_core", core)
    t = np.arange(8001, dtype=float) * 0.1
    v = np.sin(np.arange(8001, dtype=float) / 17) + 0.2
    first = hot233.estimate("prony", _Prony(), t, v)
    first_calls = len(calls)
    assert first_calls > 0

    changed_tail = v.copy()
    changed_tail[3000:] += 0.25
    reused = hot233.estimate("prony", _Prony(), t, changed_tail)
    assert len(calls) - first_calls < first_calls
    assert np.array_equal(first[:3000], reused[:3000], equal_nan=True)

    before = len(calls)
    shifted_t = t.copy()
    shifted_t[:3000] += 0.001
    hot233.estimate("prony", _Prony(), shifted_t, changed_tail)
    assert len(calls) - before == first_calls

    before = len(calls)
    changed_prefix = changed_tail.copy()
    changed_prefix[100] += 1
    hot233.estimate("prony", _Prony(), t, changed_prefix)
    assert len(calls) - before == first_calls


def test_cache_is_bounded_per_method(monkeypatch):
    hot233.clear_cache()
    monkeypatch.setattr(hot233, "_prony_core", _fake_result)
    t = np.arange(8001, dtype=float)
    for index in range(10):
        v = np.full(8001, float(index + 1))
        hot233.estimate("prony", _Prony(), t, v)
    assert len(hot233._PREFIX_CACHE["prony"]) == 8
    assert len(hot233._PREFIX_CACHE["esprit"]) == 0


def test_koopman_holds_failed_update_then_recovers(monkeypatch):
    def core(window, dt):
        if window[-1] == 11.0:
            raise RuntimeError("injected decomposition error")
        return 60.0 + window[-1] / 100.0

    monkeypatch.setattr(hot233, "_koopman_core", core)
    t = np.arange(31, dtype=float)
    y = hot233.estimate("koopman", _Koopman(), t, t + 1)
    assert (y[:20] == 60.01).all()
    assert y[20] == 60.21


def test_prefix_does_not_change_last_hold_or_stride(monkeypatch):
    for name, cls, fn in (
        ("koopman", _Koopman, _fake_koopman),
        ("esprit", _Esprit, _fake_esprit),
        ("prony", _Prony, _fake_result),
    ):
        monkeypatch.setattr(hot233, "_" + name + "_core", fn)
        x = cls()
        x.execution_stride = 7
        t = np.arange(8001, dtype=float)
        v = np.sin(t / 10)
        hot233.clear_cache()
        hot233.estimate(name, x, t, v)
        v[3000:] *= -1
        warm = hot233.estimate(name, x, t, v)
        hot233.clear_cache()
        cold = hot233.estimate(name, x, t, v)
        assert np.array_equal(warm, cold, equal_nan=True)
