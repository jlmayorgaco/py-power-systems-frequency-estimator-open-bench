"""Boundary checks for the offline laboratory handoff in #276."""

import csv
from hashlib import sha256
from importlib import metadata
import json
from pathlib import Path
import shutil
import sys

import pytest
from typer.testing import CliRunner

from openfreqbench.cli.app import app

_METHOD = "private276_method.py"
_MODULE = "private276_helper.py"
_WEIGHT = "private276_parameters.bin"
_ASSETS = ("--module", _MODULE, "--weight", _WEIGHT)
_MARKER = "loaded-candidate"


def _hash(path):
    return sha256(path.read_bytes()).hexdigest()


def _lab(*args, rejected=False):
    result = CliRunner().invoke(app, ["lab", *map(str, args)])
    if rejected:
        assert result.exit_code == 2, (result.output, result.exception)
        return result.output
    assert result.exit_code == 0, (result.output, result.exception)
    return json.loads(result.stdout)


@pytest.fixture(scope="module")
def author(tmp_path_factory):
    home = tmp_path_factory.mktemp("private276")
    marker = f"from pathlib import Path\nPath({_MARKER!r}).touch()\n"
    (home / _METHOD).write_text(
        marker
        + "print('confidential-estimator')\ndef estimate(t, v): return t * 0 + 60\n",
        encoding="utf-8",
    )
    (home / _MODULE).write_text(marker + "# confidential-helper\n", encoding="utf-8")
    (home / _WEIGHT).write_bytes(b"confidential-weights")
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(home)
        result = _lab(
            "run",
            _METHOD,
            "-o",
            "bundle",
            "--trials",
            "1",
            "--dependency",
            "pytest",
            *_ASSETS,
        )
        assert Path(_MARKER).exists()
        Path(_MARKER).unlink()
        assert result["bundle_sha256"] == _hash(Path("bundle/bundle.json"))
    return home


@pytest.fixture
def bundle(author, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name in (_METHOD, _MODULE, _WEIGHT):
        shutil.copyfile(author / name, tmp_path / name)
    return shutil.copytree(author / "bundle", tmp_path / "review")


def test_handoff_contains_only_identities_of_private_assets(bundle):
    for path in bundle.rglob("*"):
        assert "private276" not in path.name
        if path.is_file():
            data = path.read_bytes()
            assert b"private276" not in data
            assert b"confidential-" not in data
    raw = (bundle / "bundle.json").read_bytes()
    for name in (_METHOD, _MODULE, _WEIGHT):
        assert _hash(Path(name)).encode() in raw
    with (bundle / "evidence/scores.csv").open(encoding="utf-8", newline="") as stream:
        identities = dict.fromkeys(
            row["signal_sha256"] for row in csv.DictReader(stream)
        )
    assert json.loads(raw)["input_sha256"] == list(identities)


def test_review_does_not_execute_local_code_or_claim_reproduction(bundle, author):
    digest = _hash(bundle / "bundle.json")
    report = _lab("verify", bundle, "--expected-sha256", digest)
    assert report["integrity"] == "verified"
    assert report["predictions_reproduced"] is False
    assert not Path(_MARKER).exists()
    assert not (author / _MARKER).exists()


@pytest.mark.parametrize("changed", [_METHOD, _MODULE, _WEIGHT, "digest"])
def test_reproduction_rejects_drift_before_loading_code(bundle, changed):
    digest = _hash(bundle / "bundle.json")
    if changed == "digest":
        digest = "0" * 64
    else:
        path = Path(changed)
        path.write_bytes(path.read_bytes() + b"\n")
    _lab(
        "reproduce",
        bundle,
        _METHOD,
        "--expected-sha256",
        digest,
        *_ASSETS,
        rejected=True,
    )
    assert not Path(_MARKER).exists()


@pytest.mark.parametrize("replacement", [None, "0.0.0"], ids=["missing", "changed"])
def test_author_dependency_drift_allows_review_but_blocks_replay(
    bundle,
    monkeypatch,
    replacement,
):
    installed = metadata.version

    def version(name):
        if name != "pytest":
            return installed(name)
        if replacement is None:
            raise metadata.PackageNotFoundError(name)
        return replacement

    monkeypatch.setattr(metadata, "version", version)
    digest = _hash(bundle / "bundle.json")
    report = _lab("verify", bundle, "--expected-sha256", digest)
    assert report["integrity"] == "verified"
    assert report["environment_differences"] == ["pytest"]
    assert report["predictions_reproduced"] is False
    _lab(
        "reproduce",
        bundle,
        _METHOD,
        "--expected-sha256",
        digest,
        *_ASSETS,
        rejected=True,
    )
    assert not Path(_MARKER).exists()


@pytest.mark.parametrize("extra", ["unexpected.py", "evidence/traces/unexpected.py"])
def test_injected_artifact_is_rejected_without_import(bundle, extra):
    shutil.copyfile(_METHOD, bundle / extra)
    _lab("verify", bundle, rejected=True)
    assert not Path(_MARKER).exists()


def test_link_to_identical_evidence_outside_bundle_is_rejected(bundle):
    evidence = bundle / "evidence"
    outside = evidence.rename(bundle.parent / "external")
    if sys.platform == "win32":
        # Directory junctions need no symlink privilege on Windows.
        from _winapi import CreateJunction

        CreateJunction(str(outside), str(evidence))
    else:
        evidence.symlink_to(outside, target_is_directory=True)
    _lab("verify", bundle, rejected=True)


def test_verify_checks_input_identities_against_the_evidence(bundle):
    path = bundle / "bundle.json"
    original = json.loads(path.read_bytes())["input_sha256"][0]
    path.write_bytes(path.read_bytes().replace(original.encode(), b"0" * 64))
    _lab("verify", bundle, rejected=True)


def test_missing_core_pin_is_invalid_even_if_the_lock_digest_matches(bundle):
    manifest = bundle / "bundle.json"
    lock = bundle / "requirements.lock"
    metadata = json.loads(manifest.read_bytes())
    version = metadata["versions"].pop("numpy")
    lock.write_bytes(lock.read_bytes().replace(f"numpy=={version}\n".encode(), b""))
    metadata["lock_sha256"] = _hash(lock)
    manifest.write_text(json.dumps(metadata), encoding="utf-8")
    _lab("verify", bundle, rejected=True)


def test_rehashing_a_false_score_does_not_pass_review(bundle):
    evidence = bundle / "evidence"
    scores = evidence / "scores.csv"
    manifest = evidence / "manifest.json"
    metadata = bundle / "bundle.json"
    old_score, old_manifest = _hash(scores), _hash(manifest)
    with scores.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    rows[0]["rmse_mhz"] = "123456789.0"
    with scores.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    manifest.write_bytes(
        manifest.read_bytes().replace(old_score.encode(), _hash(scores).encode()),
    )
    new_hash = _hash(manifest).encode()
    (evidence / "manifest.sha256").write_bytes(new_hash + b"\n")
    metadata.write_bytes(metadata.read_bytes().replace(old_manifest.encode(), new_hash))
    assert "Rescoring" in _lab("verify", bundle, rejected=True)
    assert not Path(_MARKER).exists()
