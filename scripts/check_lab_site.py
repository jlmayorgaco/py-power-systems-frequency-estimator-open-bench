"""Verify a built laboratory and optionally compare it with the public deployment."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import time
from urllib.parse import urljoin, urlsplit
from urllib.request import urlopen

PORTABLE = "d9f6423c841381c26f08747358d160fd43dd70fe905da81519d1a2d9a5eecc83"
SIMD = "22df1cc614964a9519e5493b316e9871fd29fd85c52889afc290d65ea363fe27"


def verify(site: Path, url: str | None = None) -> None:
    manifest = json.loads((site / "manifest.json").read_bytes())
    if manifest["schema"] != "ofb-wire-v2":
        raise ValueError("Unexpected stream protocol")
    files = [
        "index.html",
        "manifest.json",
        "sw.js",
        *manifest["assets"],
        *manifest["on_demand"],
    ]
    for key, expected in (("portable", PORTABLE), ("simd", SIMD)):
        meta = manifest["modules"][key]
        if meta["sha256"] != expected or meta["file"] != f"{key}.{expected[:16]}.wasm":
            raise ValueError("Unknown stream module")
        files.append(meta["file"])
    if (
        set(manifest["studies"]) != {"panel-web-v1", "registry-web-v1"}
        or "studies.html" not in files
    ):
        raise ValueError("Missing research worker")
    hashes = {meta["file"]: meta["sha256"] for meta in manifest["modules"].values()}
    if "lazy_sha256" in manifest:
        if set(manifest["lazy_sha256"]) != set(manifest["on_demand"]):
            raise ValueError("Unexpected lazy asset list")
        hashes.update(manifest["lazy_sha256"])
    kernel = manifest.get("panel_kernel_sha256", "")
    if not re.fullmatch(r"[a-f0-9]{64}", kernel):
        raise ValueError("Missing panel accelerator")
    block = f"panel233.{kernel[:16]}.wasm"
    hashes[block] = kernel
    solver = manifest.get("subspace_kernel_sha256", "")
    if not re.fullmatch(r"[a-f0-9]{64}", solver):
        raise ValueError("Missing subspace accelerator")
    subspace = f"subspace338.{solver[:16]}.wasm"
    hashes[subspace] = solver
    hashes["studies.html"] = manifest["studies_page_sha256"]
    browser_files = []
    if "browser_runtime" in manifest:
        runtime = manifest["browser_runtime"]
        studio = manifest["studio_sha256"]
        hashes[f"studio.{studio[:16]}.wasm"] = studio
        browser_files = [
            f"studio.{studio[:16]}.wasm",
            runtime["job"],
            runtime["compiler"],
            runtime["example"]["file"],
        ]
        for key in ("python", "draws", "example"):
            hashes[runtime[key]["file"]] = runtime[key]["sha256"]
        if runtime["job"] not in files or runtime["compiler"] not in files:
            raise ValueError("Missing interpreter or compiler worker")
    for name, value in manifest["studies"].items():
        hashes[f"{name.split('-')[0]}.{value[:16]}.zip"] = value
    if not set(hashes).issubset(files):
        raise ValueError("Missing pinned asset")
    for name in files:
        file = site / name
        if not file.resolve().is_relative_to(site.resolve()) or not file.is_file():
            raise ValueError(f"Missing or unexpected asset {name}")
        raw = file.read_bytes()
        digest = sha256(raw).hexdigest()
        tag = re.search(r"\.([a-f0-9]{16})\.", name)
        if (
            not raw
            or (tag and tag[1] != digest[:16])
            or digest != hashes.get(name, digest)
        ):
            raise ValueError(f"Invalid asset {name}")
    if not url:
        return
    if urlsplit(url).scheme != "https" or not url.endswith("/"):
        raise ValueError("Use an HTTPS directory URL")
    for name in [
        "manifest.json",
        "",
        "studies.html",
        "sw.js",
        manifest["modules"]["portable"]["file"],
        block,
        subspace,
        *browser_files,
    ]:
        expected = (site / (name or "index.html")).read_bytes()
        for retry in range(6):
            try:
                with urlopen(urljoin(url, name), timeout=20) as response:
                    if (
                        name.endswith(".wasm")
                        and response.headers.get_content_type() != "application/wasm"
                    ):
                        raise ValueError("Wrong WebAssembly MIME type")
                    if response.read(len(expected) + 1) != expected:
                        raise ValueError(f"Stale file {name}")
                break
            except (OSError, ValueError):
                if retry == 5:
                    raise
                time.sleep(5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--url")
    args = parser.parse_args()
    verify(args.directory, args.url)
    print("Laboratory assets verified")
