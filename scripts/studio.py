"""Build static browser Studio or serve the optional loopback workstation."""

import argparse
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import subprocess
from threading import BoundedSemaphore

from scripts import build_lab
from scripts.serve_lab import Lab

ROOT = build_lab.ROOT
SRC = ROOT / "lab/studio"
SITE = ROOT / "artifacts/method-studio"
RUST = "ofb-local:studio-rust-1.87"
LIMIT = 65536
SAMPLES = 8001
CAPACITY = BoundedSemaphore(4)
PYTHON = Path(__file__).with_name("studio_guest.py").read_text(encoding="utf8")

# These are fixed tool invocations. Source reaches stdin only, never the shell.
RUST_BUILD = """
rustc --target wasm32-unknown-unknown --edition=2021 --crate-type=lib -O \
    --emit=obj -o /tmp/m.o -
linker="$(rustc --print sysroot)/lib/rustlib/$(rustc -vV | sed -n 's/host: //p')/bin/rust-lld"
"$linker" -flavor wasm --no-entry --export=version --export=reset --export=step \
    --export-memory --initial-memory=131072 --max-memory=131072 \
    -z stack-size=65536 --strip-all /tmp/m.o -o /tmp/m.wasm
cat /tmp/m.wasm
"""
CPP_BUILD = """
/emsdk/upstream/bin/clang++ --target=wasm32-unknown-unknown -std=c++17 \
    -O2 -ffp-contract=off -fno-fast-math -nostdlib -x c++ - \
    -Wl,--no-entry,--export=version,--export=reset,--export=step,--export-memory,--initial-memory=131072,--max-memory=131072,--strip-all \
    -o /tmp/m.wasm
cat /tmp/m.wasm
"""
ROUTES = {
    "/prepare/rust": (RUST, ["bash", "-ec", RUST_BUILD]),
    "/prepare/cpp": (build_lab.IMAGE, ["bash", "-ec", CPP_BUILD]),
    "/prepare/python": (
        build_lab.IMAGE,
        ["python3", "-I", "-S", "-c", PYTHON, "check"],
    ),
    "/evaluate/python": (build_lab.IMAGE, ["python3", "-I", "-S", "-c", PYTHON, "run"]),
}
RUNTIME = sha256(json.dumps(ROUTES, sort_keys=True).encode()).hexdigest()


def build(directory: Path, *, browser=False):
    """Use a fresh output directory so no unreviewed files are published."""
    directory.mkdir(parents=True, exist_ok=True)
    if any(directory.iterdir()):
        raise ValueError("Choose an empty destination for the laboratory")
    npm = shutil.which("npm.cmd") or shutil.which("npm")
    if not npm:
        raise RuntimeError("Install Node.js and npm to build the studio")
    for folder in [SRC, ROOT / "web/panel"]:
        subprocess.run(
            [npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund"],
            cwd=folder,
            check=True,
        )
    subprocess.run(["docker", "build", "-t", RUST, str(SRC)], check=True)
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "-v",
            f"{ROOT}:/src:ro",
            "-v",
            f"{directory}:/out",
            "-w",
            "/src/lab/studio",
            RUST,
            "rustc",
            "--edition=2021",
            "--crate-type=cdylib",
            "--target=wasm32-unknown-unknown",
            "-Copt-level=s",
            "-Cpanic=abort",
            "-Cstrip=symbols",
            "src/lib.rs",
            "-o",
            "/out/studio.wasm",
        ],
        check=True,
    )
    runtime = RUNTIME
    if browser:
        from scripts.browser_studio import prepare

        example = tool(
            "/prepare/rust",
            (SRC / "method.rs").read_text(encoding="utf8").encode(),
        )
        runtime = prepare(directory, example)
    build_lab.build(
        directory,
        True,
        ROOT / "web/panel/node_modules/pyodide",
        studio=runtime,
    )


def request_size(path, headers, port):
    origin = f"127.0.0.1:{port}"
    if (
        path not in ROUTES
        or headers.get("Host") != origin
        or headers.get("Origin") != "http://" + origin
        or headers.get("Sec-Fetch-Site") != "same-origin"
        or headers.get("Content-Type") != "application/octet-stream"
        or headers.get("X-OFB-Studio") != RUNTIME
        or "Transfer-Encoding" in headers
    ):
        raise ValueError("Use the local studio from its own tab")
    size = int(headers.get("Content-Length", "0"))
    extra = SAMPLES * 8 if path == "/evaluate/python" else 0
    if not 0 < size - extra <= LIMIT:
        raise ValueError("Source must be 1 to 65536 bytes")
    return size


def tool(path, payload):
    """One offline container per compilation or Python record. No host mounts."""
    image, args = ROUTES[path]
    run = path == "/evaluate/python"
    size = len(payload) - (SAMPLES * 8 if run else 0)
    if not 0 < size <= LIMIT:
        raise ValueError("Invalid source length")
    payload[:size].decode("utf8")
    if path.endswith("/python"):
        payload = size.to_bytes(4, "little") + payload
    # Bound both diagnostics and output. The inner timeout outlives a lost client.
    cmd = [
        "docker",
        "run",
        "--rm",
        "-i",
        "--pull=never",
        "--network",
        "none",
        "--user",
        "65534:65534",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=48",
        "--cpus=1",
        "--memory=512m",
        "--tmpfs",
        "/tmp:size=48m,noexec,nosuid,nodev",
        "--entrypoint",
        "/bin/bash",
        image,
        "-o",
        "pipefail",
        "-c",
        'timeout -k 1 15 "$@" 2>/tmp/errors | head -c 65537; '
        'status=$?; head -c 2048 /tmp/errors >&2; exit "$status"',
        "tool",
        *args,
    ]
    result = subprocess.run(cmd, input=payload, capture_output=True, timeout=30)
    if result.returncode:
        error = result.stderr[:2048].decode("utf8", errors="replace")
        raise ValueError(error.strip() or "Local method failed or timed out")
    output = result.stdout
    if run and len(output) != SAMPLES * 8:
        raise ValueError("Expected 8001 float64 results")
    if not path.endswith("/python") and (
        len(output) > LIMIT or not output.startswith(b"\0asm")
    ):
        raise ValueError("Expected a Wasm module up to 64 KiB")
    return output


class Studio(Lab):
    """No CORS, wildcard interface or fallback to a remote service."""

    timeout = 35

    def do_POST(self):
        try:
            size = request_size(self.path, self.headers, self.server.server_port)
        except ValueError:
            self.send_error(403)
            return
        if not CAPACITY.acquire(blocking=False):
            self.send_error(429)
            return
        try:
            payload = self.rfile.read(size)
            if len(payload) != size:
                raise ValueError("Incomplete upload")
            data = tool(self.path, payload)
            self.send_response(200)
            mime = "application/octet-stream"
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            data = str(exc).encode("utf8")[:2048]
            self.send_response(422)
            mime = "text/plain;charset=utf-8"
        finally:
            CAPACITY.release()
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=SITE)
    parser.add_argument("--port", type=int, default=8920)
    parser.add_argument("--build-only", action="store_true")
    parser.add_argument(
        "--browser",
        action="store_true",
        help="Build the static site, with no local execution helper",
    )
    args = parser.parse_args()
    if not shutil.which("docker"):
        parser.error("Start Docker with Linux containers")
    directory = args.directory.resolve()
    if not (directory / "manifest.json").is_file():
        build(directory, browser=args.browser)
    manifest = json.loads((directory / "manifest.json").read_bytes())
    if args.browser:
        if "browser_runtime" not in manifest:
            parser.error("Choose a fresh directory for a static build")
        return
    if manifest.get("studio_runtime") != RUNTIME:
        parser.error("Build a fresh studio in an empty directory")
    if args.build_only:
        return
    with ThreadingHTTPServer(
        ("127.0.0.1", args.port),
        partial(Studio, directory=str(directory)),
    ) as server:
        print(f"http://127.0.0.1:{server.server_port}/studies.html", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
