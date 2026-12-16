"""Synthetic analytic controls for field protocol v1."""

from datetime import datetime, timedelta
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from openfreqbench.application.field import agreement, phase_estimates
from openfreqbench.cli.app import app
from openfreqbench.io.field_pmu import HEADER, Frame


def stream(n: int = 10, rate: float = 0, reported: float = 0) -> list[Frame]:
    frames = []
    for i in range(n):
        t = i / 50
        # The initial offset forces a wrap in the first window.
        angle = 179 + 360 * (0.125 * t + rate * t**2 / 2)
        frames.append(
            Frame(
                datetime(2022, 10, 25) + timedelta(seconds=t),
                1,
                (angle + 180) % 360 - 180,
                50.125 + rate * t + reported,
            ),
        )
    return frames


@pytest.mark.parametrize("rate", [0, 2, -2])
def test_midpoint_on_constant_and_ramp(rate: float) -> None:
    frames = stream(rate=rate)
    assert frames[0].angle_deg > 0 > frames[4].angle_deg
    summary = agreement(frames)
    assert summary["pairs"] == 5
    assert summary["boundary_midpoints"] == 4
    for m in summary["methods"].values():
        assert m["rms_mhz"] < 1e-9


def test_reporting_channel_used_only_for_scoring() -> None:
    frames = stream(reported=0.01)
    assert phase_estimates([f.angle_deg for f in frames[:6]]) == pytest.approx(
        (50.125, 50.125),
    )
    for m in agreement(frames)["methods"].values():
        assert m["bias_mhz"] == pytest.approx(-10)
        assert m["p95_abs_mhz"] == pytest.approx(10)


def test_gap_excludes_every_affected_window() -> None:
    frames = stream(14)
    result = agreement(frames[:6] + frames[8:])
    assert result["pairs"] == 2
    assert result["gap_count"] == 1
    assert result["missing_frames"] == 2
    assert result["gap_excluded_midpoints"] == 7


def test_invalid_support() -> None:
    with pytest.raises(ValueError, match="six consecutive"):
        agreement(stream(5))
    with pytest.raises(ValueError, match="20 ms grid"):
        agreement(stream()[::-1])
    with pytest.raises(ValueError, match="half-turn"):
        phase_estimates([0, 0, 0, -180, 0, 0])


def test_pmu_cli_is_local_and_does_not_overwrite(tmp_path: Path) -> None:
    path = tmp_path / "input.csv"
    out = tmp_path / "result.json"
    lines = [",".join(HEADER)]
    for f in stream(6):
        t = f.timestamp.isoformat(timespec="milliseconds").split("T")[1]
        lines.append(
            f"25/10/2022 {t},1,{f.angle_deg}," + "1," * 22 + f"{f.frequency_hz},0",
        )
    path.write_text("\n".join(lines), encoding="utf-8")
    args = ["pmu", str(path)]
    runner = CliRunner()
    raw = runner.invoke(app, args)
    assert raw.exit_code == 0, raw.output
    assert json.loads(raw.stdout)["pairs"] == 1
    assert str(tmp_path) not in raw.stdout
    args += ["-o", str(out)]
    assert runner.invoke(app, args).exit_code == 0
    assert runner.invoke(app, args).exit_code != 0
    assert json.loads(out.read_text()) == json.loads(raw.stdout)
    path.write_text("bad input")
    assert runner.invoke(app, ["pmu", str(path)]).exit_code != 0
