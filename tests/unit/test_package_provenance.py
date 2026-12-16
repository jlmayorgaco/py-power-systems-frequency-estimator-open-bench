"""Check project metadata independently of the protocol and native ABI."""

from pathlib import Path
import sys

from scripts.release_notes import render_release_notes
from typer.testing import CliRunner
import yaml

from openfreqbench import __version__
from openfreqbench.application.protocol import EvaluationProtocol
from openfreqbench.cli.app import app
from openfreqbench.io.trace_store import SCHEMA

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

ROOT = Path(__file__).resolve().parents[2]


def test_project_license_and_package_boundary():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))
    metadata = project["project"]
    assert metadata["license"] == "Apache-2.0"
    assert metadata["license-files"] == ["LICENSE", "THIRD_PARTY_NOTICES.md"]
    assert not any("MIT License" in line for line in metadata["classifiers"])
    assert "Apache License" in (ROOT / "LICENSE").read_text(encoding="utf8")
    assert project["tool"]["setuptools"]["packages"]["find"]["include"] == [
        "openfreqbench*",
    ]
    assert (
        project["tool"]["setuptools"]["dynamic"]["version"]["attr"]
        == "openfreqbench._version.__version__"
    )


def test_version_identity_and_protocol_have_independent_sources():
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == f"openfreqbench {__version__}"
    assert SCHEMA == "ofb-study-v1"
    assert EvaluationProtocol.event(60).protocol_id == "event-v1"
    assert not __version__.startswith("event-")


def test_citation_and_release_notes_describe_the_source_version():
    citation = yaml.safe_load((ROOT / "CITATION.cff").read_text(encoding="utf8"))
    assert citation["version"] == __version__
    log = (ROOT / "CHANGELOG.md").read_text(encoding="utf8")
    latest = next(line for line in log.splitlines() if line.startswith("## "))
    date = citation.get("date-released", "Unreleased")
    assert latest == f"## [{__version__}] - {date}"
    if latest.endswith("Unreleased"):
        assert "date-released" not in citation
        assert "development" in citation["message"]
    notes = render_release_notes("", version=__version__, curated_changelog=log)
    assert "No highlights were supplied" not in notes
    assert f"## OpenFreqBench {__version__}" in notes
