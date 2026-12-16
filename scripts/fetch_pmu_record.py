"""Download and verify the pinned, openly licensed KIOS PMU1 file."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from urllib.request import urlopen

DOI = "10.5281/zenodo.8343635"
URL = "https://zenodo.org/api/records/8343635/files/PMU1%20data_25102022.csv/content"
SHA256 = "66ee6e3003d4bc5376048bf7866975327e477d3fc7e5f1616810613928629777"
MD5 = "6001c602f616ae5f34fa562c264a14c3"
SIZE_BYTES = 7741355
DEFAULT_PATH = Path("artifacts/pmu-source/pmu1.csv")


def verify_bytes(data: bytes) -> None:
    """Check the pinned size, SHA-256 and Zenodo's published MD5."""
    if len(data) != SIZE_BYTES:
        raise ValueError("PMU record size differs from the pinned source")
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("PMU record SHA-256 differs from the pinned source")
    if hashlib.md5(data, usedforsecurity=False).hexdigest() != MD5:
        raise ValueError("PMU record MD5 differs from the Zenodo metadata")


def fetch_record(path: Path) -> None:
    """Download the pinned file on request, preserving existing files."""
    if path.exists():
        verify_bytes(path.read_bytes())
        return
    with urlopen(URL, timeout=60) as response:
        data = response.read(SIZE_BYTES + 1)
    verify_bytes(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(data)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument(
        "--download",
        action="store_true",
        help="Fetch the pinned Zenodo file",
    )
    action.add_argument(
        "--verify",
        action="store_true",
        help="Verify an existing local file",
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_PATH)
    args = parser.parse_args()
    try:
        if args.download:
            fetch_record(args.output)
        verify_bytes(args.output.read_bytes())
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps({"doi": DOI, "sha256": SHA256, "size_bytes": SIZE_BYTES}))


if __name__ == "__main__":
    main()
