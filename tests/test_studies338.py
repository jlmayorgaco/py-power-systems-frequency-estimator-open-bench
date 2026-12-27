"""Verify the optional WebAssembly panel boundary without running a full campaign."""

from hashlib import sha256
import importlib
import json
import shutil
import subprocess
import sys
from unittest.mock import patch

import numpy as np
import pytest
from scripts import build_studies


def test_panel_dispatches_five_compiled_methods_and_rejects_bad_outputs(
    tmp_path,
    monkeypatch,
):
    bundle = tmp_path / "panel.zip"
    build_studies.panel_zip(bundle)
    monkeypatch.syspath_prepend(str(bundle))
    with patch.dict(sys.modules):
        runtime = importlib.import_module("runtime")

    class Estimator:
        def estimate(self, t, v):
            return np.full_like(v, 60.0)

    monkeypatch.setattr(runtime, "_CLASSES", [(Estimator, {})] * 16)
    reference = json.loads(runtime.run("F34", 0))
    calls = []

    def filters(name, voltage):
        calls.append(("filters", name))
        return np.full_like(voltage, 60.0)

    def subspace(name, voltage):
        calls.append(("subspace", name))
        assert voltage.dtype == np.float64 and voltage.shape == (8001,)
        hz = np.full_like(voltage, 60.0)
        hz[:100] = np.nan
        return hz

    result = json.loads(runtime.run("F34", 0, accelerated=filters, subspace=subspace))
    assert result["input_sha256"] == reference["input_sha256"]
    assert result["failures"] == []
    assert calls == [
        ("subspace", "esprit"),
        ("filters", "ipdft"),
        ("subspace", "koopman"),
        ("subspace", "prony"),
        ("filters", "tft"),
    ]
    for name in ("prony", "koopman", "esprit"):
        i = runtime.MODULES.index(name)
        assert result["plot"]["series"][i][:6] == [None] * 5 + [60.0]
        assert reference["plot"]["series"][i][0] == 60.0
    for bad in (
        np.ones(8000),
        np.ones(8001, dtype=np.float32),
        np.full(8001, np.nan),
        np.ma.masked_all(8001),
        np.r_[np.inf, np.ones(8000)],
    ):
        with pytest.raises(ValueError):
            runtime.run("F34", 0, accelerated=filters, subspace=lambda *_a, v=bad: v)


def test_studies_pin_and_verify_the_separate_lazy_module(tmp_path, monkeypatch):
    monkeypatch.setattr(build_studies, "install_python", lambda *_: [])
    (tmp_path / "panel233.wasm").write_bytes(b"filters")
    (tmp_path / "subspace338.wasm").write_bytes(b"subspace")
    assets, lazy, _ = build_studies.package(tmp_path, tmp_path)
    digest = sha256(b"subspace").hexdigest()
    filename = f"subspace338.{digest[:16]}.wasm"
    assert filename in lazy and filename not in assets
    assert (tmp_path / filename).read_bytes() == b"subspace"
    worker, controller, _ = assets
    for file in (worker, controller):
        script = (tmp_path / file).read_text(encoding="utf8")
        assert digest in script and filename in script
    node = shutil.which("node")
    if not node:
        return
    probe = """
const assert = require("node:assert/strict");
const vm = require("node:vm");
const script = require("node:fs").readFileSync(process.argv[1], "utf8");
const messages = [];
const scope = {
    self: {location: {href: "http://localhost/"}, postMessage: msg => messages.push(msg)},
    URL, crypto: require("node:crypto").webcrypto,
    fetch: async () => ({ok: true, arrayBuffer: async () => Uint8Array.of(1, 2, 3).buffer}),
};
vm.runInNewContext(script, scope);
(async () => {
    const kernel = vm.runInNewContext("accelerator.sha256", scope);
    await scope.self.onmessage({data: {kind:"panel", kernel}});
    assert.match(messages[0].error, /Unexpected subspace kernel identity/);
    await assert.rejects(vm.runInNewContext("verified(subspace)", scope), /Mismatched study/);
})().catch(err => { console.error(err); process.exitCode = 1; });
"""
    subprocess.run([node, "-e", probe, str(tmp_path / worker)], check=True)
