"""Test transport, scope and integrity of a private study package."""

import json
import shutil

import numpy as np
import pytest

from openfreqbench.cli.recipes import DEFAULT
from openfreqbench.io.recipes import load_recipe
from openfreqbench.io.trace_store import DirectoryTraceStore
from openfreqbench.reports.html_report import from_store
from openfreqbench.reports.reproduction_bundle import create_bundle, verify_bundle
from openfreqbench.runners.study import run_study


def test_relocation_allowlist_and_corruption(tmp_path):
    source = tmp_path / "source"
    run_study(load_recipe(DEFAULT, engine="python", runs=1), source)
    (source / "contact.txt").write_text("Private")
    (source / "evidence" / "scratch.txt").write_text("Private")
    package = create_bundle(source, tmp_path / "copy")
    target = tmp_path / "relocated"
    shutil.copytree(package, target)
    assert not list(target.rglob("*.txt"))
    assert verify_bundle(target) == 1
    meta = json.loads((target / "bundle.json").read_text())
    assert meta["configuration"]["runs"] == 1 and meta["visibility"] == "private"
    assert meta["versions"]["code_sha256"] and str(tmp_path) not in str(meta)
    store = DirectoryTraceStore(target / "evidence")
    trial = next(store.read())
    model = from_store(store)
    measured = model.figures[1].figure.axes[0].lines[0].get_ydata()
    first = trial.predictions[0]
    np.testing.assert_allclose(
        measured[first.valid],
        (first.frequency_hz - trial.case.reference_hz)[first.valid],
    )
    assert np.isnan(measured[~first.valid]).all()
    (target / "unlisted.txt").write_text("unlisted")
    with pytest.raises(ValueError, match="Unexpected"):
        verify_bundle(target)
    (target / "unlisted.txt").unlink()
    trace = next(target.rglob("*.npz"))
    trace.write_bytes(trace.read_bytes() + b"tampered")
    with pytest.raises(ValueError, match="checksum"):
        verify_bundle(target)
