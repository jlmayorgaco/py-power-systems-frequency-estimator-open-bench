"""Deployment verification covers every asset in the lab manifest."""

from contextlib import contextmanager
from hashlib import sha256
import io
import json

import pytest
from scripts import check_lab_site


def make_site(tmp_path, monkeypatch, *, browser=True, duplicate=False):
    site = tmp_path / "site"
    site.mkdir()
    blobs = {}

    def add(name, data):
        blobs[name] = data
        path = site / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return sha256(data).hexdigest()

    portable_hash = sha256(b"portable").hexdigest()
    simd_hash = sha256(b"simd").hexdigest()
    add(f"portable.{portable_hash[:16]}.wasm", b"portable")
    add(f"simd.{simd_hash[:16]}.wasm", b"simd")
    monkeypatch.setattr(check_lab_site, "PORTABLE", portable_hash)
    monkeypatch.setattr(check_lab_site, "SIMD", simd_hash)
    assets = ["app.js", "worker.js", "draws.js", "studies.html"]
    if duplicate:
        assets.append("worker.js")
    for name in assets:
        add(name, name.encode())
    lazy_hash = add("lazy.js", b"lazy module")
    add("index.html", b"index")
    add("manifest.json", b"placeholder")
    add("sw.js", b"service worker")
    studies = {}
    study_files = []
    for key in ("panel-web-v1", "registry-web-v1"):
        value = sha256(key.encode()).hexdigest()
        studies[key] = value
        study_file = f"{key.split('-')[0]}.{value[:16]}.zip"
        add(study_file, key.encode())
        study_files.append(study_file)
    assets += study_files
    panel = sha256(b"panel kernel").hexdigest()
    subspace = sha256(b"subspace kernel").hexdigest()
    panel_file = f"panel233.{panel[:16]}.wasm"
    subspace_file = f"subspace338.{subspace[:16]}.wasm"
    add(panel_file, b"panel kernel")
    add(subspace_file, b"subspace kernel")
    assets += [panel_file, subspace_file]
    manifest = {
        "schema": "ofb-wire-v2",
        "assets": assets,
        "on_demand": ["lazy.js"],
        "lazy_sha256": {"lazy.js": lazy_hash},
        "modules": {
            "portable": {
                "file": f"portable.{portable_hash[:16]}.wasm",
                "sha256": portable_hash,
            },
            "simd": {"file": f"simd.{simd_hash[:16]}.wasm", "sha256": simd_hash},
        },
        "studies": studies,
        "studies_page_sha256": sha256(b"studies.html").hexdigest(),
        "panel_kernel_sha256": panel,
        "subspace_kernel_sha256": subspace,
    }
    if browser:
        runtime_files = {
            "python": "python.js",
            "draws": "draws.js",
            "job": "job.js",
            "compiler": "compiler.js",
            "example": "example.json",
        }
        for name in set(runtime_files.values()):
            digest = add(name, name.encode())
            if name in ("python.js", "draws.js", "example.json"):
                runtime_files[
                    name.split(".")[0] if name != "example.json" else "example_sha"
                ] = digest
        studio_hash = sha256(b"studio").hexdigest()
        add(f"studio.{studio_hash[:16]}.wasm", b"studio")
        manifest["studio_sha256"] = studio_hash
        manifest["browser_runtime"] = {
            "job": "job.js",
            "compiler": "compiler.js",
            "example": {"file": "example.json"},
            "python": {"file": "python.js", "sha256": runtime_files["python"]},
            "draws": {"file": "draws.js", "sha256": runtime_files["draws"]},
        }
        # Runtime support files are part of the manifest asset inventory.
        manifest["assets"] += [
            "python.js",
            "job.js",
            "compiler.js",
            f"studio.{studio_hash[:16]}.wasm",
            "example.json",
        ]
        manifest["browser_runtime"]["example"]["sha256"] = runtime_files["example_sha"]
    add("manifest.json", json.dumps(manifest).encode())
    return site, blobs


def install_urlopen(monkeypatch, blobs, *, alter=None, mime=None, failures=None):
    calls = []

    class Response:
        def __init__(self, name):
            self.body = io.BytesIO(alter(name, blobs[name]) if alter else blobs[name])
            self.headers = type(
                "Headers",
                (),
                {"get_content_type": lambda self: mime or "application/wasm"},
            )()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size=-1):
            return self.body.read(size)

    @contextmanager
    def open_url(target, timeout=20):
        name = target.rsplit("/", 1)[-1] or "index.html"
        calls.append(name)
        if failures and failures.get(name, 0):
            failures[name] -= 1
            raise OSError("not propagated yet")
        yield Response(name)

    monkeypatch.setattr(check_lab_site, "urlopen", open_url)
    monkeypatch.setattr(check_lab_site.time, "sleep", lambda _: None)
    return calls


def test_live_checks_each_distinct_manifest_asset_and_compatible_old_build(
    tmp_path,
    monkeypatch,
):
    site, blobs = make_site(tmp_path, monkeypatch, browser=False, duplicate=True)
    calls = install_urlopen(monkeypatch, blobs)
    check_lab_site.verify(site, "https://lab.example/")
    assert len(calls) == len(set(calls))
    assert set(calls) == set(blobs)


@pytest.mark.parametrize("target", ["draws.js", "worker.js", "studies.html", "lazy.js"])
def test_live_missing_or_corrupt_assets_fail(tmp_path, monkeypatch, target):
    site, blobs = make_site(tmp_path, monkeypatch)
    calls = install_urlopen(
        monkeypatch,
        blobs,
        alter=lambda name, data: b"bad" if name == target else data,
    )
    with pytest.raises(ValueError, match="Stale file"):
        check_lab_site.verify(site, "https://lab.example/")
    assert target in calls


def test_wasm_mime_and_stale_bytes_are_rejected(tmp_path, monkeypatch):
    site, blobs = make_site(tmp_path, monkeypatch, browser=False)
    install_urlopen(monkeypatch, blobs, mime="application/octet-stream")
    with pytest.raises(ValueError, match="MIME"):
        check_lab_site.verify(site, "https://lab.example/")
    install_urlopen(
        monkeypatch,
        blobs,
        alter=lambda name, data: data + b"x" if name == "sw.js" else data,
    )
    with pytest.raises(ValueError, match="Stale file"):
        check_lab_site.verify(site, "https://lab.example/")


@pytest.mark.parametrize(
    "bad",
    ["../escape.js", "https://evil.example/a.js", "%2e%2e/escape.js"],
)
def test_manifest_asset_names_cannot_escape_or_change_origin(
    tmp_path,
    monkeypatch,
    bad,
):
    site, _ = make_site(tmp_path, monkeypatch, browser=False)
    manifest = json.loads((site / "manifest.json").read_text())
    manifest["assets"].append(bad)
    (site / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="Invalid asset name"):
        check_lab_site.verify(site, "https://lab.example/")


def test_live_retry_handles_propagation(tmp_path, monkeypatch):
    site, blobs = make_site(tmp_path, monkeypatch, browser=False)
    calls = install_urlopen(monkeypatch, blobs, failures={"draws.js": 1})
    check_lab_site.verify(site, "https://lab.example/")
    assert calls.count("draws.js") == 2


@pytest.mark.parametrize("target", ["worker.js", "draws.js"])
def test_live_missing_worker_and_draw_fail_after_propagation_retries(
    tmp_path,
    monkeypatch,
    target,
):
    site, blobs = make_site(tmp_path, monkeypatch)
    failures = {target: 6}
    calls = install_urlopen(monkeypatch, blobs, failures=failures)
    with pytest.raises(OSError):
        check_lab_site.verify(site, "https://lab.example/")
    assert calls.count(target) == 6


@pytest.mark.parametrize(
    "prefix",
    ["job.js", "compiler.js", "panel233.", "studio.", "panel."],
)
def test_required_files_must_be_declared_even_if_present(tmp_path, monkeypatch, prefix):
    site, _ = make_site(tmp_path, monkeypatch)
    manifest = json.loads((site / "manifest.json").read_text())
    manifest["assets"] = [s for s in manifest["assets"] if not s.startswith(prefix)]
    (site / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="Missing"):
        check_lab_site.verify(site)
