"""Exercise the installed command surface and audit the persisted denominator."""

import csv
import json

import pytest
from typer.testing import CliRunner

from openfreqbench.cli.app import app
from openfreqbench.io.trace_store import file_hash


@pytest.mark.parametrize("cls,span,edge", [("P", 2, 2), ("M", 5, 7)])
@pytest.mark.parametrize("nominal", [50, 60])
def test_measurement_exports(tmp_path, cls, span, edge, nominal):
    cli = CliRunner()
    out = tmp_path / "screen"
    cmd = [
        "iec-screen",
        "--class",
        cls,
        "--nominal",
        str(nominal),
        "-o",
        str(out),
        "--method",
        "TFT",
        "--method",
        "ZeroCrossing",
    ]
    result = cli.invoke(app, cmd)
    assert result.exit_code == 0, result.output
    summary = json.loads((out / "summary.json").read_text())
    assert summary["reports_sha256"] == file_hash(out / "reports.csv")
    with (out / "reports.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    tone_count = 5 * nominal + 1
    ramp_count = 2 * span * nominal + 1
    assert len(rows) == 2 * (tone_count * 3 + ramp_count * 2)
    assert {(row["class"], int(row["nominal_hz"])) for row in rows} == {(cls, nominal)}
    assert len(summary["cases"]) == 5
    for case in summary["cases"]:
        ramp = case["case"] in ("rising", "falling")
        assert case["reporting_fps"] == nominal
        assert case["sample_rate_hz"] == 160 * nominal
        assert case["exclusion_frames_each_end"] == (edge if ramp else 0)
        tft, zc = case["methods"]
        assert tft["fe_mhz"]["expected"] == (ramp_count if ramp else tone_count)
        assert tft["method"] == "TFT"
        assert tft["fe_mhz"]["valid"] == tft["fe_mhz"]["expected"]
        assert zc["rfe_hz_s"]["status"] == "unavailable"
        assert zc["rfe_hz_s"]["peak"] is None
        if case["case"] == "nominal":
            assert tft["fe_mhz"]["status"] == "within_limit"
            assert tft["rfe_hz_s"]["status"] == "within_limit"
    assert cli.invoke(app, cmd).exit_code != 0
    assert (
        cli.invoke(
            app,
            ["iec-screen", "--nominal", "45", "-o", str(tmp_path / "bad")],
        ).exit_code
        != 0
    )
    assert not (tmp_path / "bad").exists()
