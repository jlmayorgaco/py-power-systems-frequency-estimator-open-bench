"""Check the two KIOS recordings on their original calendar, before resampling."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from urllib.request import urlopen

from scripts.fetch_pmu_record import DEFAULT_PATH, DOI, fetch_record, verify_bytes

from openfreqbench.io.field_pmu import iter_pmu

SECOND = DEFAULT_PATH.with_name("pmu2.csv")
URL = "https://zenodo.org/api/records/8343635/files/PMU2%20data%2014042022.csv/content"
SIZE = 7_747_431
HASH = "67e0e02f05ea3e1b15d5266a47a252afbee92f41e6ef9402ece6d8d7dcfae0f5"


def verify_second(data: bytes) -> None:
    if len(data) != SIZE or hashlib.sha256(data).hexdigest() != HASH:
        raise ValueError("Expected the original KIOS PMU2 recording")


def check_overlap(first: Path, second: Path) -> dict[str, object]:
    """Report exact common local timestamps. Overlap alone cannot prove clock sync."""
    a, b = ([r.timestamp for r in iter_pmu(p)] for p in (first, second))
    common = len(set(a).intersection(b))
    return {
        "ranges": [[s[0].isoformat(), s[-1].isoformat()] for s in (a, b)],
        "counts": [len(a), len(b)],
        "common_local_timestamps": common,
        "decision": "check synchronization" if common else "reject pairing",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="Fetch missing files")
    args = parser.parse_args()
    if args.download:
        fetch_record(DEFAULT_PATH)
        if not SECOND.exists():
            with urlopen(URL, timeout=90) as response:
                data = response.read(SIZE + 1)
            verify_second(data)
            with SECOND.open("xb") as file:
                file.write(data)
    verify_bytes(DEFAULT_PATH.read_bytes())
    verify_second(SECOND.read_bytes())
    result = check_overlap(DEFAULT_PATH, SECOND)
    if result["common_local_timestamps"]:
        raise ValueError("Negative control failed, recheck the recordings")
    print(json.dumps({"doi": DOI, **result}, indent=2))


if __name__ == "__main__":
    main()
