"""Controles adversariales independientes para el estudio de cruces."""

import numpy as np
import pytest
from scripts.cycle260 import CrossingStream, signal


def test_step_roots_against_closed_form():
    fs = 12000
    _, _, roots, onset = signal("step:80.1", fs, 60)
    # Fase inicial de 0,37 rad; después del salto de frecuencia la fase es continua.
    onset_s = onset / fs
    for sample, polarity in roots:
        t = sample / fs
        cycles = 60 * min(t, onset_s) + 80.1 * max(0, t - onset_s) + 0.37 / (2 * np.pi)
        twice = round(2 * cycles)
        assert 2 * cycles == pytest.approx(twice, abs=1e-8)
        assert polarity == ("up" if twice % 2 == 0 else "down")


def test_zero_touch_can_create_spurious_crossing():
    # Una tangencia muestreada no contiene un cambio de signo.
    model = CrossingStream("alternating260", 10000)
    model.block([1.0, 0.0, 1.0])
    assert len(model.events) == 1
    assert model.events[0]["polarity"] == "up"
    assert model.events[0]["decision"] == "anchor"


def test_missing_both_polarities_is_unidentifiable():
    # Dos secuencias observadas idénticas admiten interpretaciones físicas distintas.
    fs = 10000
    t = np.arange(4500) / fs
    observed = np.sin(2 * np.pi * 40.05 * t + 0.37)
    a, b = CrossingStream("alternating260", fs), CrossingStream("alternating260", fs)
    assert a.block(observed) == b.block(observed.copy())
    assert a.events == b.events
    assert a.value == pytest.approx(40.05, abs=0.001)
