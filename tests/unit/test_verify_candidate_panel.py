"""Verify candidate reports without importing submitted methods."""

import hashlib
import json
from pathlib import Path
import shutil
from types import SimpleNamespace
from zipfile import ZipFile

import numpy as np
import pytest

from openfreqbench.runners import panel_candidate as panel


def sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


@pytest.fixture(scope="module")
def report(tmp_path_factory):
    root = tmp_path_factory.mktemp("candidate-panel")
    patch = pytest.MonkeyPatch()
    cases = ("F01", "F02")
    plan = {"settings": [{"estimator": f"m{i}"} for i in range(16)]}
    hashes = {
        f"{case}-{b:02}": sha(f"trace-{case}-{b}") for case in cases for b in range(60)
    }
    patch.setattr(panel, "PRIMARY", cases)
    patch.setattr(panel, "read_plan", lambda _: plan)
    patch.setattr(panel, "read_runtime", lambda _: {})
    pin = panel.fingerprint([panel.fingerprint(plan), {}, hashes])
    patch.setattr(panel, "verified_inventory", lambda *_: (pin, 0, hashes))
    patch.setattr(panel, "_test_pin", pin, raising=False)
    time = np.arange(8001) / 10000
    ref = np.full(8001, 60.0)
    controls = np.full((16, 8001), 60.01)

    def records(_, case, identity):
        for b in range(60):
            yield SimpleNamespace(
                block=b,
                time=time,
                voltage=ref,
                reference=ref,
                predictions=controls,
                failures=[""] * 16,
                trace_sha256=hashes[f"{case}-{b:02}"],
                input_sha256=sha(f"input-{case}-{b}"),
            )

    class Candidate:
        mode = "offline"
        sha256 = "b" * 64

        def __init__(self):
            self.calls = 0

        def predict(self, *_):
            self.calls += 1
            if self.calls == 2:
                raise ArithmeticError()
            if self.calls == 3:
                return np.full_like(ref, 1e308)
            return ref + 0.02

    patch.setattr(panel, "records", records)
    patch.setattr(panel, "load_method", lambda _: Candidate())
    result = root / "report"
    panel.compare_candidate(Path("unused.py"), root, result, panel._test_pin)
    patch.setattr(panel, "load_method", lambda _: pytest.fail("Verifier loaded code"))
    yield result
    patch.undo()


def reseal(path):
    manifest_path = path / "manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    for name in manifest["files"]:
        manifest["files"][name] = panel.file_hash(path / name)

    manifest_path.write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def test_verified_with_documented_exception(report):
    result = panel.verify_candidate(
        report,
        report.parent,
        panel._test_pin,
        panel.file_hash(report / "manifest.json"),
    )
    assert result["planned_trials"] == 120
    assert result["window_scores"] == 4080
    assert result["candidate_exceptions"] == 1
    assert result["failed_trials"] == 2
    assert (report / "support.csv").read_text().count("nonfinite_rmse") == 2


def test_reseal_of_unchanged_files_preserves_manifest(report, tmp_path):
    result = tmp_path / "result"
    shutil.copytree(report, result)
    reseal(result)
    original = panel.file_hash(report / "manifest.json")
    assert panel.file_hash(result / "manifest.json") == original
    panel.verify_candidate(result, result.parent, panel._test_pin, original)


def test_non_array_members_are_rejected(tmp_path):
    path = tmp_path / "bad.npz"
    with ZipFile(path, "w") as archive:
        for key in ("input_sha256", "predictions"):
            archive.writestr(f"{key}.npy", b"not an array")
    with pytest.raises(ValueError, match="Invalid candidate"):
        panel.read_candidate_array(path)


def test_extreme_finite_errors_keep_support_and_units(tmp_path):
    with np.errstate(over="raise", invalid="raise"):
        scores, shared, marginal = panel.shared_scores(
            np.full(8001, 60.0),
            np.full((16, 8001), 60.0),
            np.full(8001, 1e200),
        )
        assert np.all(shared == 1.0) and np.all(marginal == 1.0)
        assert scores[:, -1] == pytest.approx([1e203, 1e203])
        effects = panel._effects(
            tmp_path / "effects.csv",
            np.linspace(0.0, 1e203, 60)[:, None],
            ["control"],
            "onset",
        )
        assert float(effects[0][2]) == pytest.approx(5e202)
        assert np.isfinite(float(effects[0][-1]))


@pytest.mark.parametrize(
    "mutation",
    ["prediction", "identity", "scores", "effects", "support", "html", "missing"],
)
def test_rejects_resealed_changes(report, tmp_path, mutation):
    result = tmp_path / "report"
    shutil.copytree(report, result)
    if mutation in ("prediction", "identity"):
        path = result / "candidate" / "F01.npz"
        with np.load(path, allow_pickle=False) as arrays:
            predictions = arrays["predictions"].copy()
            ids = arrays["input_sha256"].copy()
        if mutation == "prediction":
            predictions[0, 3001] += 0.1
        else:
            ids[0] = "c" * 64
        np.savez(path, predictions=predictions, input_sha256=ids)
    elif mutation == "missing":
        (result / "scores.csv").unlink()
    else:
        path = result / ("index.html" if mutation == "html" else f"{mutation}.csv")
        path.write_bytes(path.read_bytes() + b"altered")
    if mutation != "missing":
        reseal(result)
    with pytest.raises(ValueError):
        panel.verify_candidate(result, result.parent, panel._test_pin)


def test_external_manifest_digest_rejects_reseal(report, tmp_path):
    result = tmp_path / "report"
    shutil.copytree(report, result)
    digest = panel.file_hash(result / "manifest.json")
    with (result / "index.html").open("ab") as stream:
        stream.write(b"changed")
    reseal(result)
    with pytest.raises(ValueError, match="externally retained"):
        panel.verify_candidate(result, result.parent, panel._test_pin, digest)
