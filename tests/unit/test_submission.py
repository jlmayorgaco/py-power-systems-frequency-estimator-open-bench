"""Local submission claims are strictly allowlisted and bound to verified evidence."""

import json
from pathlib import Path
import socket

import pytest
from typer.testing import CliRunner

from openfreqbench.cli.app import app
from openfreqbench.cli.recipes import DEFAULT
from openfreqbench.io.recipes import load_recipe
from openfreqbench.reports.reproduction_bundle import create_bundle
from openfreqbench.reports.submission import (
    canonical,
    export_submission,
    public_claim,
    validate_submission,
    verify_submission,
)
from openfreqbench.runners.study import run_study


@pytest.fixture(scope="module")
def bundles(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    root = tmp_path_factory.mktemp("submission")
    result = []
    for seed in (42, 43):
        study = root / f"study-{seed}"
        run_study(
            load_recipe(DEFAULT, runs=1, engine="python", master_seed=seed),
            study,
        )
        result.append(create_bundle(study, root / f"bundle-{seed}"))
    return result[0], result[1]


def test_allowlist_rejects_private_values() -> None:
    claim = public_claim(
        {
            "configuration": {
                "runs": 1,
                "scenario": {"id": "IBR_Fault_v1"},
                "seed": 42,
                "path": r"C:\Users\Private",
                "notes": "raw observation",
            },
            "plan_sha256": "a" * 64,
            "machine": "private-host",
        },
    )
    assert set(claim) == {"plan_sha256", "scenario", "trials"}
    assert "Private" not in json.dumps(claim)
    for count in (True, 0, -1, 1.5, "1"):
        with pytest.raises(ValueError):
            public_claim(
                {
                    "configuration": {
                        "runs": count,
                        "scenario": {"id": "IBR_Fault_v1"},
                    },
                    "plan_sha256": "a" * 64,
                },
            )


def test_round_trip_tampering_and_unrelated_bundle(
    bundles: tuple[Path, Path],
    tmp_path: Path,
) -> None:
    first, second = bundles
    output = tmp_path / "claim.json"
    claim = export_submission(first, output)
    assert output.read_text(encoding="utf-8") == canonical(claim)
    assert verify_submission(first, output) == claim
    with pytest.raises(FileExistsError):
        export_submission(first, output)
    with pytest.raises(ValueError):
        verify_submission(second, output)
    for key, value in (
        ("notes", "raw observation"),
        ("content_sha256", "0" * 64),
        ("evidence_sha256", "C:/Users/private"),
    ):
        changed = {**claim, key: value}
        with pytest.raises(ValueError):
            validate_submission(changed)
    with pytest.raises(ValueError):
        validate_submission({**claim, "study": {**claim["study"], "trials": True}})
    output.write_text('{"schema":"a","schema":"b"}', encoding="utf-8")
    with pytest.raises(ValueError):
        verify_submission(first, output)


def test_cli_is_explicit_local_and_never_uploads(
    bundles: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def no_network(*args: object, **kwargs: object) -> None:
        raise AssertionError("Unexpected network access")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    bundle = bundles[0]
    output = tmp_path / "claim.json"
    runner = CliRunner()
    assert (
        runner.invoke(app, ["publish", str(bundle), "--export", str(output)]).exit_code
        != 0
    )
    assert not output.exists()
    assert runner.invoke(app, ["publish", str(bundle), "--dry-run"]).exit_code == 0
    assert not output.exists()
    args = ["publish", str(bundle), "--dry-run"]
    assert runner.invoke(app, [*args, "--export", str(output)]).exit_code == 0
    assert runner.invoke(app, [*args, "--verify", str(output)]).exit_code == 0
    assert (
        runner.invoke(
            app,
            [*args, "--export", str(output), "--verify", str(output)],
        ).exit_code
        != 0
    )
