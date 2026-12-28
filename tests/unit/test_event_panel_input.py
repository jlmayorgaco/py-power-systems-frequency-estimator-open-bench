"""Input adapter tests for panel report traces."""

import csv
import io

import pytest

from openfreqbench.plotting.panel_input import select_panel_trace


def _trace(*, missing_method: bool = False) -> str:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(
        (
            "case",
            "block",
            "time_ms",
            "voltage_pu",
            "reference_hz",
            "Estimator A",
            "Estimator B",
        ),
    )
    for case in ("F34", "F35"):
        for i in range(5201):
            t = (i - 200) / 10
            method = "" if missing_method and i == 1 else f"60.{i % 10}"
            writer.writerow((case, 0, str(t), "1.000", "60.0", method, "59.9"))
    return stream.getvalue()


def test_selects_requested_case_and_converts_relative_time_without_resampling() -> None:
    converted = select_panel_trace(_trace(missing_method=True), "F35", "Estimator A")
    reader = csv.DictReader(io.StringIO(converted))
    assert reader.fieldnames == ["time_s", "voltage_pu", "reference_hz", "estimate_hz"]
    rows = list(reader)
    assert len(rows) == 5201
    assert rows[0] == {
        "time_s": "-0.02",
        "voltage_pu": "1.000",
        "reference_hz": "60.0",
        "estimate_hz": "60.0",
    }
    assert rows[1]["estimate_hz"] == ""
    assert rows[-1]["time_s"] == "0.5"


@pytest.mark.parametrize(
    "case,method",
    [("F36", "Estimator A"), ("F34", "time_ms"), ("F34", "absent")],
)
def test_rejects_unrelated_case_reserved_or_missing_method(
    case: str,
    method: str,
) -> None:
    with pytest.raises(ValueError):
        select_panel_trace(_trace(), case, method)


@pytest.mark.parametrize(
    "replacement",
    [
        lambda text: text.replace(
            "Estimator A,Estimator B",
            "Estimator A,Estimator A",
            1,
        ),
        lambda text: text.replace("F34,0,-20.0", "F34,0,-19.9", 1),
        lambda text: text.replace("F34,0,-20.0", "F99,0,-20.0", 1),
        lambda text: text + "F34,0,-20.0,1.000,60.0,60.0,59.9\n",
        lambda text: text.replace(
            "F34,0,-20.0,1.000,60.0,60.0",
            "F34,0,-20.0,1.000,60.0,nan",
            1,
        ),
    ],
)
def test_rejects_malformed_or_invalid_trace(replacement) -> None:
    with pytest.raises(ValueError):
        select_panel_trace(replacement(_trace()), "F34", "Estimator A")


def test_rejects_missing_selected_row() -> None:
    text = _trace()
    lines = text.splitlines()
    del lines[1]
    with pytest.raises(ValueError):
        select_panel_trace("\n".join(lines) + "\n", "F34", "Estimator A")
