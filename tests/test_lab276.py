"""The replay must compare predictions even when the file is unchanged."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from openfreqbench.cli.app import app


@pytest.mark.parametrize("failed", [False, True])
def test_replay_saved_outputs_and_failure_labels(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failed: bool,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TEST_HZ", "60")
    Path("model.py").write_text(
        "import os\ndef estimate(t,v):\n"
        + (
            "    raise ArithmeticError('private details')"
            if failed
            else "    return t*0+float(os.environ['TEST_HZ'])"
        ),
        encoding="utf-8",
    )
    runner = CliRunner()
    result = runner.invoke(
        app,
        ["lab", "run", "model.py", "--trials", "1", "-o", "saved"],
    )
    code = 3 if failed else 0
    assert result.exit_code == code, result.output
    run = json.loads(result.stdout)
    args = [
        "lab",
        "reproduce",
        "saved",
        "model.py",
        "--expected-sha256",
        run["bundle_sha256"],
    ]
    replay = runner.invoke(app, args)
    assert replay.exit_code == code, replay.output
    report = json.loads(replay.stdout)
    assert report["replay_matches_saved_arrays"] is True
    assert report["predictions_reproduced"] is (not failed)
    assert report["failed_trials"] == (5 if failed else 0)
    if not failed:
        monkeypatch.setenv("TEST_HZ", "61")
        changed = runner.invoke(app, args)
        assert changed.exit_code == 2
        assert "Prediction mismatch" in changed.output
