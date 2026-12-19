"""Offline CLI and numerical traces without vendoring the P03 checkout."""

import csv
import json

import numpy as np
import pytest
from typer.testing import CliRunner

from openfreqbench.application.control_audit import CASES, COUNT
from openfreqbench.cli.commands.panel import panel_app
from openfreqbench.reports import control_audit as reports
from openfreqbench.runners import control_audit as runner


def test_cli_preserves_history(tmp_path):
    sentinel = tmp_path / "existing.json"
    sentinel.write_text("keep")
    result = CliRunner().invoke(
        panel_app,
        ["audit", "--p03", "offline", "-o", str(tmp_path)],
    )
    assert result.exit_code == 1 and "new audit directory" in result.output
    assert sentinel.read_text() == "keep"


@pytest.mark.parametrize("failed", [False, True])
def test_cli_independent_replay_and_offline_drilldown(tmp_path, monkeypatch, failed):
    out = tmp_path / "new"

    def simulate(repo, output):
        (output / "traces").mkdir(parents=True)

        def predict(t, v):
            if failed:
                raise ArithmeticError("synthetic")
            return runner.Trace(np.full(COUNT, 60.0))

        rows, pair = runner._assess(output, "zcd", "ZeroCrossing", predict, "test")
        for side in ("registry", "p03"):
            pair[side]["declared_latency_samples"] = 0
        audit = dict(
            profile="224-v1",
            pairs={"zcd": pair},
            registry=runner.inventory(),
            historical={"zcd": {}},
            p03_revision="test",
            atol_hz=1e-8,
            fs_hz=10000,
        )
        (output / "audit.json").write_text(json.dumps(audit), encoding="utf-8")
        with (output / "comparison.csv").open(
            "w",
            encoding="utf-8",
            newline="",
        ) as csv_file:
            writer = csv.DictWriter(csv_file, list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        return int(not pair["complete"])

    monkeypatch.setattr(runner, "run_audit", simulate)
    monkeypatch.setattr(reports, "CANDIDATES", {"zcd": "ZeroCrossing"})
    result = CliRunner().invoke(
        panel_app,
        ["audit", "--p03", "offline", "-o", str(out)],
    )
    assert result.exit_code == (3 if failed else 0), result.exception
    html = (out / "zcd.html").read_text(encoding="utf-8")
    assert all(f"traces/zcd-{c}.npz" in html for c in CASES)
    assert ("Incomplete comparison" in html) == failed
    assert 'href="zcd.html"' in (out / "index.html").read_text(encoding="utf-8")
    assert "https://" not in html
    path = out / "traces/zcd-off_nominal.npz"
    if not failed:
        with np.load(path, allow_pickle=False) as trace:
            assert trace["registry_valid"].nonzero()[0][0] == 47
            assert trace["registry_hz"][118] == 60.0
            assert trace["registry_hz"][119] == pytest.approx(
                59.30001922425738,
                abs=1e-10,
            )
    path.write_bytes(b"bad")
    with pytest.raises(ValueError, match="checksum"):
        reports.render_audit(out)
    (out / "comparison.csv").write_text("case,module\n", encoding="ascii")
    with pytest.raises(ValueError, match="Incomplete"):
        reports.render_audit(out)


def test_independent_crossing_model_rejects_delayed_p03(tmp_path):
    from scripts.check_control_traces import predict, verify

    result, expected = predict()
    assert result["first_difference_index"] == 119
    folder = tmp_path / "traces"
    folder.mkdir()
    path = folder / "zcd-off_nominal.npz"
    local = runner._local("ZeroCrossing", expected["time_s"], expected["voltage_pu"])
    values = dict(expected, registry_hz=local.hz, registry_valid=local.valid)
    np.savez(path, **values)
    assert verify(tmp_path, expected)["registry_valid_exact"]
    np.savez(path, **dict(values, p03_hz=np.roll(values["p03_hz"], 1)))
    with pytest.raises(AssertionError):
        verify(tmp_path, expected)
