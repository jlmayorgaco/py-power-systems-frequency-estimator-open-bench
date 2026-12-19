import numpy as np
import pytest
from scripts.profile232 import block, check_reuse, measure, parity, scalar, summary

from openfreqbench.application.panel_signals import generate


def test_streaming_parity():
    _, voltage, _, _ = generate("F34", 0)
    parity(scalar(voltage), block(voltage))


def test_reuse_identity():
    check_reuse()


def test_measurement_contract():
    rows = measure({"a": lambda: np.ones(3)}, 5)
    assert len(rows) == 5
    assert summary(rows)["a"]["minimum"] <= summary(rows)["a"]["median"]
    with pytest.raises(ValueError):
        measure({}, 0)


def test_profiled_replay_seals_the_linked_inventory(tmp_path, monkeypatch):
    import json

    from scripts.profile232 import replay

    from openfreqbench.reports import panel, panel_figures, panel_trace
    from openfreqbench.runners import panel_report as report

    def tables(evidence, output):
        list(report.records())
        report.score()
        report.summarize_effects()
        (output / "scores.csv").write_text("score", encoding="utf8")
        return {"records": 1}

    monkeypatch.setattr(report, "_tables", tables)
    monkeypatch.setattr(report, "records", lambda: iter([1]))
    monkeypatch.setattr(report, "score", lambda: None)
    monkeypatch.setattr(report, "summarize_effects", lambda: None)
    monkeypatch.setattr(panel_figures, "render_figures", lambda path: None)
    monkeypatch.setattr(panel_trace, "render_trace", lambda path: None)
    monkeypatch.setattr(
        panel,
        "render_page",
        lambda path: (path / "index.html").write_text("manifest.json", encoding="utf8"),
    )
    stages, _ = replay(tmp_path, tmp_path)
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert stages["inventory"] >= 0
    assert manifest == {
        "schema": "panel-report-inventory-v1",
        "files": report._files(tmp_path),
    }
    assert set(manifest["files"]) == {"scores.csv", "index.html"}
