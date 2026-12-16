"""Compare the deployed guide and its versioned assets to the reviewed build."""

from __future__ import annotations

import html
from pathlib import Path
import sys
import time
from urllib.parse import parse_qs, urljoin, urlsplit
from urllib.request import urlopen

from scripts.site_version import ASSET, BADGE


def expected_files(site: Path) -> dict[str, bytes]:
    """Collect the two researcher entry points and all local landing-page assets."""
    files = {
        "": (site / "index.html").read_bytes(),
        "getting-started/": (site / "getting-started/index.html").read_bytes(),
    }
    index = files[""].decode("utf-8")
    stamps = BADGE.findall(index)
    if (
        len(stamps) != 1
        or BADGE.findall(files["getting-started/"].decode("utf-8")) != stamps
    ):
        raise ValueError("missing or inconsistent build stamps")
    version = stamps[0].partition("Documentation build: ")[2].partition("<")[0]
    if not version:
        raise ValueError("missing deployment version")
    extensions = set()
    for match in ASSET.finditer(index):
        url = html.unescape(match["url"])
        parts = urlsplit(url)
        path = Path(parts.path)
        if (
            parts.scheme
            or parts.netloc
            or parts.path.startswith("/")
            or path.suffix not in {".css", ".js"}
        ):
            continue
        if ".." in path.parts or parse_qs(parts.query).get("v") != [version]:
            raise ValueError(f"unversioned or unexpected local asset {url}")
        files[url] = (site / path).read_bytes()
        extensions.add(path.suffix)
    if extensions != {".css", ".js"}:
        raise ValueError("missing stylesheet or script")
    return files


def verify(site: Path, base_url: str, attempts: int = 6) -> None:
    """Retry stale cached copies, but never accept a different build."""
    if urlsplit(base_url).scheme != "https" or not urlsplit(base_url).netloc:
        raise ValueError("expected an HTTPS deployment URL")
    if attempts < 1:
        raise ValueError("attempts must be positive")
    files = expected_files(site)
    for remaining in reversed(range(attempts)):
        try:
            for relative, expected in files.items():
                url = urljoin(base_url.rstrip("/") + "/", relative)
                with urlopen(url, timeout=15) as response:
                    if (
                        response.status != 200
                        or response.read(len(expected) + 1) != expected
                    ):
                        raise OSError(f"stale or incomplete deployment at {url}")
            print(f"Verified {len(files)} deployed pages and assets")
            return
        except OSError:
            if not remaining:
                raise
            time.sleep(10)


if __name__ == "__main__":
    directory = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("build/site")
    verify(directory, sys.argv[1])
