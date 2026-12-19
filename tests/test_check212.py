"""Failure controls for the independent Kalman evidence audit."""

import csv

import numpy as np
import pytest
from scripts import check212 as audit


def test_signal_reproducible_and_condition_paired():
    v, ref, peak = audit.signal(50, 4, "clean", 512600)
    noisy, noisy_ref, noisy_peak = audit.signal(50, 4, "snr40", 512600)
    assert np.array_equal(ref, noisy_ref)
    assert np.array_equal(peak, noisy_peak)
    assert np.array_equal(ref[:2001], np.full(2001, 49.5))
    assert not np.array_equal(v, noisy)
    assert audit.digest(v) != audit.digest(noisy)
    assert audit.digest(v) == audit.digest(audit.signal(50, 4, "clean", 512600)[0])


@pytest.mark.parametrize("rms", [False, True])
def test_amplitude_uses_only_past_samples(rms):
    v = np.linspace(-1, 1, audit.N)
    altered = v.copy()
    altered[2200:] += 10
    a = audit.amplitude_history(v, 50, rms)
    b = audit.amplitude_history(altered, 50, rms)
    assert np.array_equal(a[:2201], b[:2201])
    assert a[2201] != b[2201]
    if rms:
        assert a[199] == 1
        assert a[200] == pytest.approx(np.sqrt(2 * np.mean(v[:200] ** 2)))


def test_missing_values_and_settling_are_counted():
    ref = np.full(audit.N, 60.0)
    y = ref.copy()
    y[:333] = np.nan
    y[2000:2050] += 1
    y[2050:2100] = np.nan
    m = audit.metrics(y, np.ones(audit.N), ref, 1.0)
    assert m["first"] == 333
    assert m["valid"] == 2950
    assert m["settling_ms"] == 10
    assert audit.loss(y, ref) == pytest.approx(np.sqrt((50 + 1600 * 50) / 3000))
    with pytest.raises(ValueError):
        audit.compare_number("3000", m["valid"], "valid")


def test_paired_intersection_and_withholding():
    ref = np.full(audit.N, 60.0)
    a, b = ref + 1, ref + 2
    a[2000:2100] = np.nan
    b[2100:2200] = np.nan
    assert audit.paired_delta(a, b, ref) is None
    b[2100:2200] = 62
    assert audit.paired_delta(a, b, ref) == pytest.approx(-1)
    assert audit.interval([1.0] * 56) == (None, None, None)
    assert audit.interval([1.0] * 57) == (1.0, 1.0, 1.0)


def test_pair_table_rejects_corruption(tmp_path):
    key = ((50, 0, "clean"), "UKF", "rms", "default")
    values = {key: [-1.0] * 60}
    path = tmp_path / "pairs.csv"
    fields = [
        "nominal",
        "slope",
        "noise",
        "method",
        "arm",
        "baseline",
        "eligible",
        "delta_hz",
        "lo_hz",
        "hi_hz",
    ]
    row = dict(zip(fields, [50, 0, "clean", "UKF", "rms", "default", 60, -1, -1, -1]))

    def write(rows):
        with path.open("w", newline="", encoding="utf8") as f:
            writer = csv.DictWriter(f, fields)
            writer.writeheader()
            writer.writerows(rows)

    write([row])
    audit.check_pairs(tmp_path, values)
    write([{**row, "delta_hz": 0}])
    with pytest.raises(ValueError, match="delta_hz"):
        audit.check_pairs(tmp_path, values)
    write([row, row])
    with pytest.raises(ValueError, match="Duplicate"):
        audit.check_pairs(tmp_path, values)


def test_duplicate_grid_rejected():
    row = dict(
        nominal="50",
        slope="0",
        noise="clean",
        seed="512600",
        method="UKF",
        arm="rms",
        q=".05",
        r=".01",
    )
    with pytest.raises(ValueError, match="Duplicate"):
        audit.unique_rows([row, row])
