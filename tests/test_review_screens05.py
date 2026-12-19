"""Independent screen and trajectory checks for milestone 0.5."""

import numpy as np
import pytest

from openfreqbench.metrics.iec_2018 import Profile, error_screen


@pytest.mark.parametrize(
    "scale,limit",
    [(1000, 5), (1000, 10), (1, 0.1), (1, 0.2), (1, 0.4)],
)
def test_screen_symmetric_boundary_and_missing_denominator(scale, limit):
    ref = np.full(4, 60.0 if scale == 1000 else 0.0)
    estimates = ref + np.array([-limit, limit, -limit - 0.01, np.nan]) / scale
    result = error_screen(estimates, ref, limit=limit, scale=scale)
    assert result["expected"] == 4 and result["valid"] == 3
    assert result["violations"] == 1 and result["status"] == "exceeds_limit"
    assert result["peak"] == pytest.approx(limit + 0.01)
    assert error_screen(np.full(4, np.nan), ref, limit=limit)["status"] == "unavailable"


def test_crashed_method_keeps_scheduled_reports(monkeypatch):
    from openfreqbench.application import iec_2018
    from openfreqbench.scenarios.iec_2018 import Signal

    def fail(*args, **kwargs):
        raise RuntimeError("private details")

    class Writer:
        def __init__(self):
            self.rows = []

        def writerow(self, row):
            self.rows.append(row)

    monkeypatch.setattr(iec_2018, "_predict", fail)
    t = np.arange(4) / 8000
    case = Signal(
        "nominal",
        8000,
        t,
        np.ones(4),
        np.full(4, 50.0),
        0,
        np.array([1, 3]),
        0,
    )
    writer = Writer()
    row = iec_2018.measure(Profile(50, "P"), case, "TFT", writer)
    assert row["status"] == "method_error" and row["reason"] == "RuntimeError"
    assert row["fe_mhz"]["expected"] == 2 and row["fe_mhz"]["valid"] == 0
    assert row["rfe_hz_s"]["status"] == "unavailable"
    assert len(writer.rows) == 2 and all(r[-2:] == ["", ""] for r in writer.rows)
