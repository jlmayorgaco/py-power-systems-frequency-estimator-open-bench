"""Exercise the installed command surface and audit the persisted denominator."""

import csv
import json

from typer.testing import CliRunner

from openfreqbench.cli.app import app
from openfreqbench.io.trace_store import file_hash


def test_measurement_exports(tmp_path):
    cli = CliRunner()
    out = tmp_path / "screen"
    cmd = [
        "iec-screen",
        "--class",
        "P",
        "--nominal",
        "60",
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
    assert len(rows) == 2 * (301 * 3 + 241 * 2)
    assert len(summary["cases"]) == 5
    for case in summary["cases"]:
        tft, zc = case["methods"]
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
