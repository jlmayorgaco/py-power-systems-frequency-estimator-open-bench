"""Small local playback fixtures validate capture and reference contracts."""

import numpy as np
import pytest

from openfreqbench.adapters.playback import (
    InstrumentOutput,
    accuracy_report,
    compare_instruments,
    load_comtrade_ascii,
    load_csv_capture,
)


def test_csv_infers_10khz_preserves_holes_and_has_no_absolute_metrics_without_reference(
    tmp_path,
):
    path = tmp_path / "capture.csv"
    path.write_text("time_s,voltage_V\n0,100\n0.0001,\n0.0002,102\n")
    playback = load_csv_capture(
        path,
        time_column="time_s",
        voltage_column="voltage_V",
        base_voltage_v=100,
    )
    assert playback.fs_hz == pytest.approx(10_000)
    assert playback.voltage_pu[0] == pytest.approx(1.0)
    assert playback.valid.tolist() == [True, False, True]
    report = accuracy_report(playback, np.full(3, 60.0))
    assert report.rmse_hz is None and report.tve_percent is None
    assert not playback.can_publish
    assert "no automatic publication" in playback.restrictions


def test_csv_rejects_duplicate_clock_and_requires_reference_provenance(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("time_s,voltage_V,reference_hz\n0,100,60\n0,101,60\n")
    with pytest.raises(ValueError, match="strictly increasing"):
        load_csv_capture(
            path,
            time_column="time_s",
            voltage_column="voltage_V",
            base_voltage_v=100,
        )
    path.write_text("time_s,voltage_V,reference_hz\n0,100,60\n0.1,101,60\n")
    with pytest.raises(ValueError, match="provenance"):
        load_csv_capture(
            path,
            time_column="time_s",
            voltage_column="voltage_V",
            base_voltage_v=100,
            reference_frequency_column="reference_hz",
        )


def test_two_instruments_compare_relatively_and_keep_identity(tmp_path):
    path = tmp_path / "capture.csv"
    path.write_text("time_s,voltage_V\n0,100\n0.1,101\n0.2,102\n")
    playback = load_csv_capture(
        path,
        time_column="time_s",
        voltage_column="voltage_V",
        base_voltage_v=100,
    )
    first = InstrumentOutput(
        playback.capture_id,
        "instrument-A",
        playback.time_s,
        np.array([60.1, 60.2, 60.3]),
        np.array([True, True, True]),
    )
    second = InstrumentOutput(
        playback.capture_id,
        "instrument-B",
        playback.time_s,
        np.array([60.0, 60.0, 60.0]),
        np.array([True, False, True]),
    )
    relative = compare_instruments(first, second)
    assert relative.label == "instrument-A minus instrument-B (relative, Hz)"
    assert relative.coverage == 2
    assert np.isnan(relative.difference_hz[1])
    wrong_capture = InstrumentOutput(
        "other",
        "instrument-C",
        playback.time_s,
        second.frequency_hz,
        second.valid,
    )
    with pytest.raises(ValueError, match="same capture identity"):
        compare_instruments(first, wrong_capture)


def test_small_ascii_comtrade_uses_channel_scaling_and_base(tmp_path):
    cfg = tmp_path / "capture.cfg"
    dat = tmp_path / "capture.dat"
    cfg.write_text(
        "station,rec,1999\n"
        "1,1A,0D\n"
        "1,VA,A,,V,1,0,0,-32768,32767,100,1,P\n"
        "60\n"
        "1\n"
        "10000,2\n"
        "01/01/2020,00:00:00.000000\n"
        "01/01/2020,00:00:00.000100\n"
        "ASCII\n",
    )
    dat.write_text("1,0,100\n2,100,102\n")
    playback = load_comtrade_ascii(cfg, dat, channel_idx=0, base_voltage_v=100)
    assert playback.source_format == "comtrade-ascii"
    assert playback.fs_hz == pytest.approx(10_000)
    np.testing.assert_allclose(playback.voltage_pu, [1.0, 1.02])
    assert playback.reference_hz is None
