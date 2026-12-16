"""Compare paired frame-control summaries, excluding machine-specific timings."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

FIELDS = ("fe_abs_p95_hz", "interval_rfe_abs_p95_hz_s", "alg_latency_s")


def compare(
    left: Path,
    right: Path,
    *,
    atol: float = 1e-9,
    rtol: float = 1e-7,
) -> tuple[bool, list[str]]:
    if not all(math.isfinite(bound) and bound >= 0 for bound in (atol, rtol)):
        raise ValueError("tolerances must be finite and nonnegative")

    def load(path):
        value = json.loads(path.read_text(encoding="utf-8"))
        rows = {
            (item["scenario"], item["snr_db"], item["method"]): item
            for item in value["results"]
        }
        if not rows or len(rows) != len(value["results"]):
            raise ValueError(f"{path} has duplicate or missing observations")
        return (value["seed"], value["suite_sha256"]), rows

    schema, reference = load(left)
    config, current = load(right)
    if schema != config or reference.keys() != current.keys():
        raise ValueError("protocol, seed or scenario/SNR/method keys differ")
    passed = True
    lines = ["scenario snr_db method metric baseline candidate delta status"]
    for key in sorted(reference):
        first, second = reference[key], current[key]
        if first["n"] != second["n"]:
            raise ValueError(f"{key}: frame count changed")
        for field in FIELDS:
            a, b = float(first[field]), float(second[field])
            ok = (
                math.isfinite(a)
                and math.isfinite(b)
                and abs(b - a) <= atol + rtol * abs(a)
            )
            passed = passed and ok
            lines.append(
                f"{key[0]} {key[1]} {key[2]} {field} {a:.12g} {b:.12g} {b-a:+.6g} {'PASS' if ok else 'FAIL'}",
            )
    return passed, lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--left", required=True, type=Path)
    parser.add_argument("--right", required=True, type=Path)
    parser.add_argument("--atol", type=float, default=1e-9)
    parser.add_argument("--rtol", type=float, default=1e-7)
    args = parser.parse_args()
    try:
        passed, lines = compare(args.left, args.right, atol=args.atol, rtol=args.rtol)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print("\n".join(lines))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
