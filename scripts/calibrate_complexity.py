"""Compare measured average TTE with a supplied reference summary.

Example CI command::

    .venv-ofb/Scripts/python.exe scripts/calibrate_complexity.py compare \
      --baseline benchmarks/reference/tte_summary.json \
      --current artifacts/tte_summary.json --threshold 0.10

No performance reference values are bundled; provide one produced by a
measured run on the intended reference runner.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

from openfreqbench.profiling.complexity_regression import compare_tte_summaries


def _read_summary(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read measured TTE summary {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"summary {path} must contain a JSON object")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    compare = subparsers.add_parser(
        "compare",
        help="compare measured mean TTE to a reference",
    )
    compare.add_argument("--baseline", type=Path, required=True)
    compare.add_argument("--current", type=Path, required=True)
    compare.add_argument("--threshold", type=float, default=0.10)
    args = parser.parse_args(argv)
    try:
        report = compare_tte_summaries(
            _read_summary(args.baseline),
            _read_summary(args.current),
            threshold_fraction=args.threshold,
        )
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
