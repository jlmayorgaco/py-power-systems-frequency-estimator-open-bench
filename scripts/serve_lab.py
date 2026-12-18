"""Serve only the generated static lab on loopback."""

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
from typing import ClassVar


class Lab(SimpleHTTPRequestHandler):
    extensions_map: ClassVar[dict[str, str]] = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".wasm": "application/wasm",
        ".js": "text/javascript",
    }
    isolated = False

    def end_headers(self):
        if self.isolated:
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
        )
        cache = (
            "public, max-age=31536000, immutable"
            if re.search(r"\.[0-9a-f]{16}\.", self.path)
            else "no-cache"
        )
        self.send_header("Cache-Control", cache)
        super().end_headers()

    def list_directory(self, path):
        self.send_error(404)
        return None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--port", type=int, default=8911)
    parser.add_argument("--isolated", action="store_true")
    parser.add_argument(
        "--container",
        action="store_true",
        help="Bind all container interfaces. Publish to loopback only.",
    )
    args = parser.parse_args()
    Lab.isolated = args.isolated
    if not (args.directory / "index.html").is_file():
        parser.error("Provide a generated lab directory")
    ThreadingHTTPServer(
        ("0.0.0.0" if args.container else "127.0.0.1", args.port),
        partial(Lab, directory=str(args.directory)),
    ).serve_forever()
