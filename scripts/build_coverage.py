"""Publish a single verified registry trial for the documentation explorer."""

from __future__ import annotations

import argparse
import csv
from io import StringIO
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from openfreqbench.application.matrix import plan_matrix  # noqa: E402
from openfreqbench.io.matrix import verify_matrix  # noqa: E402

PAGE = ROOT / "docs/guide/coverage.md"
CSV = ROOT / "docs/guide/assets/coverage.csv"
START = "<!-- coverage:start -->"
END = "<!-- coverage:end -->"
COLUMNS = (
    "scenario",
    "seed",
    "method",
    "status",
    "reason",
    "input_kind",
    "reference_kind",
    "nominal_hz",
    "sample_rate_hz",
    "samples",
    "valid",
    "valid_fraction",
    "scored_samples",
    "rmse_hz",
    "common_samples",
    "common_rmse_hz",
)


def build_coverage(evidence: Path) -> tuple[str, str]:
    """Return a static summary and aggregate CSV, preserving the CLI's precision."""
    manifest = verify_matrix(evidence)
    plan = json.loads((evidence / "plan.json").read_text(encoding="utf-8"))
    if plan != plan_matrix([], [], plan["seed"], 1):
        raise ValueError("Coverage requires the full registry and exactly one trial")
    rows = json.loads((evidence / "rows.json").read_text(encoding="utf-8"))
    with StringIO(newline="") as stream:
        # The browser reads this restricted CSV directly. Reject any new field
        # requiring quoting rather than silently changing the reader's contract.
        writer = csv.DictWriter(
            stream,
            fieldnames=COLUMNS,
            extrasaction="ignore",
            quoting=csv.QUOTE_NONE,
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(rows)
        data = stream.getvalue()

    methods = len(plan["methods"])
    cases = len(plan["scenarios"])
    counts = [
        f"{count:,} {status.replace('_', ' ')}"
        for status, count in manifest["counts"].items()
    ]
    statuses = " and ".join(filter(None, [", ".join(counts[:-1]), counts[-1]]))
    shared = [row["common_samples"] for row in rows if row["status"] == "scored"]
    support = (
        f"The scored methods share only **{min(shared):,} to {max(shared):,} "
        f"sample times** per case."
        if shared
        else "No case has a frequency score."
    )
    source = (evidence / "manifest.sha256").read_text(encoding="ascii")
    summary = (
        f"The [matrix run](matrix.md) covers **{methods} methods across {cases} cases** "
        f"with one trial per case (seed {plan['seed']}). "
        f"The CLI reports {statuses} results.\n\n"
        f"{support} A single trial cannot establish a ranking.\n\n"
        f"<!-- CLI manifest SHA-256 {source} -->\n"
        f'<a id="coverage-csv" href="../assets/coverage.csv?v={source[:12]}" '
        f'data-cases="{cases}" data-methods="{methods}" download>'
        f"Download all {len(rows):,} results (CSV)</a> · "
        "[How to read the table](#reading-the-results)"
    )
    return summary, data


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path, help="Directory from ofb matrix run")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Fail on stale guide assets",
    )
    args = parser.parse_args()
    summary, data = build_coverage(args.evidence)
    page = PAGE.read_text(encoding="utf-8")
    before, rest = page.split(START, 1)
    _, after = rest.split(END, 1)
    expected = f"{before}{START}\n\n{summary}\n\n{END}{after}"
    if args.check:
        if (
            page != expected
            or not CSV.is_file()
            or CSV.read_text(encoding="utf-8") != data
        ):
            print(
                "Stale coverage summary or CSV. Run scripts/build_coverage.py.",
                file=sys.stderr,
            )
            return 1
    else:
        CSV.write_text(data, encoding="utf-8", newline="\n")
        PAGE.write_text(expected, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
