"""Tests for the scientific event export bundle."""

import csv
import hashlib
import json
from pathlib import Path

import pytest

from openfreqbench.plotting.event_bundle import export_event_bundle


def _source(path: Path, records: list[str]) -> Path:
    path.write_text(
        "time_s,voltage_pu,reference_hz,estimate_hz\n" + "\n".join(records) + "\n",
        encoding="utf-8",
    )
    return path


@pytest.mark.parametrize(
    "records",
    [
        ["0,1,60,60", "0.01,1,60,60", "0.02,1,60,60"],
        ["0,1,60,60", "0.009,0.8,60,59.7", "0.021,0.7,60.2,60.4", "0.04,1,60,60"],
        ["0,1,60,60", "0.01,,60,60.1", "0.02,1,,60.2", "0.03,1,60,"],
        ["0.1234567890123,1,60,60.01"],
    ],
)
def test_bundle_writes_vector_artifacts_and_provenance(
    tmp_path: Path,
    records: list[str],
) -> None:
    src = _source(tmp_path / "in.csv", records)
    event = 0.1234567890123 if len(records) == 1 else 0.01
    output = export_event_bundle(src, tmp_path / "bundle", event_s=event)
    assert output == tmp_path / "bundle"
    for name in (
        "event_bundle.svg",
        "event_bundle.pdf",
        "source_values.csv",
        "caption.txt",
        "manifest.json",
    ):
        assert (output / name).is_file()
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["source_sha256"] == hashlib.sha256(src.read_bytes()).hexdigest()
    assert manifest["gap_counts"]["voltage_pu"] == (
        1 if "0.01,," in "\n".join(records) else 0
    )
    with (output / "source_values.csv").open(encoding="utf-8", newline="") as handle:
        values = list(csv.DictReader(handle))
    if len(records) > 1 and records[1].endswith("59.7"):
        assert float(values[1]["error_mhz"]) == pytest.approx(-300)
    if len(records) > 1 and records[1].startswith("0.01,,"):
        assert float(values[1]["error_mhz"]) == pytest.approx(100)
    assert (
        "no interpolation"
        in (output / "caption.txt").read_text(encoding="utf-8").lower()
    )
    with pytest.raises(FileExistsError):
        export_event_bundle(src, output, event_s=event)


@pytest.mark.parametrize(
    "contents",
    [
        "time_s,voltage_pu,reference_hz,estimate_hz\n0,1,60,nan\n",
        "time_s,voltage_pu,reference_hz,estimate_hz\n0,1,60,60\n0,1,60,60\n",
        "time_s,voltage_pu,reference_hz,estimate_hz\n0,1,60\n",
        "time_s,reference_hz,voltage_pu,estimate_hz\n0,60,1,60\n",
        "time_s,voltage_pu,reference_hz,estimate_hz\n,1,60,60\n",
    ],
)
def test_invalid_csv_is_rejected(tmp_path: Path, contents: str) -> None:
    source = tmp_path / "bad.csv"
    source.write_text(contents, encoding="utf-8")
    with pytest.raises(ValueError):
        export_event_bundle(source, tmp_path / "bundle", event_s=0.0)


def test_invalid_event_or_zoom_is_rejected(tmp_path: Path) -> None:
    source = _source(tmp_path / "in.csv", ["0,1,60,60"])
    with pytest.raises(ValueError, match="event_s"):
        export_event_bundle(source, tmp_path / "a", event_s=float("nan"))
    with pytest.raises(ValueError, match="zoom_ms"):
        export_event_bundle(source, tmp_path / "b", event_s=0, zoom_ms=0)


def test_zoom_limits_ignore_offscreen_outliers_and_report_clipping(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from matplotlib.figure import Figure

    source = _source(
        tmp_path / "event.csv",
        [
            "0,1,60,60",
            "0.005,0.9,60,60.3",
            "0.1,1,60,120",
        ],
    )
    original = Figure.savefig
    seen = []

    def inspect(self, *args, **kwargs):
        seen.append([ax.get_ylim() for ax in self.axes])
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Figure, "savefig", inspect)
    out = export_event_bundle(source, tmp_path / "zoom", event_s=0, zoom_ms=20)
    manifest = json.loads((out / "manifest.json").read_bytes())
    assert manifest["zoom_bounds_s"] == [0, 0.01]
    assert "0 to 0.01 s" in (out / "caption.txt").read_text(encoding="utf-8")
    assert len(seen) == 2
    for axes in seen:
        assert axes[2][1] >= 120
        assert 60.3 <= axes[3][1] < 61
    for name, digest in manifest["files_sha256"].items():
        assert hashlib.sha256((out / name).read_bytes()).hexdigest() == digest


def test_prediction_without_a_reference_never_creates_a_score(tmp_path: Path) -> None:
    source = _source(tmp_path / "field.csv", ["0,1,,59", "1,,60,", "2,1,,61"])
    out = export_event_bundle(source, tmp_path / "field", event_s=1)
    data = json.loads((out / "manifest.json").read_bytes())
    assert data["gap_counts"]["error_mhz"] == 3
    assert "No valid samples" in (out / "event_bundle.svg").read_text(encoding="utf-8")
    with (out / "source_values.csv").open(encoding="utf-8") as stream:
        assert not any(row["error_mhz"] for row in csv.DictReader(stream))
