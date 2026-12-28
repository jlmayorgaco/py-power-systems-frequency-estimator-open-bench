"""Inspect a data-only study receipt against a locally trusted Studio build."""

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import re

CONTROLS = [
    "ekf",
    "esprit",
    "ipdft",
    "koopman",
    "lkf2",
    "pll",
    "prony",
    "ra_ekf",
    "rls",
    "sogi_fll",
    "sogi_pll",
    "tft",
    "tkeo",
    "type3_sogi_pll",
    "ukf",
    "zcd",
]
CONDITIONS = [f"F{i:02d}" for i in range(1, 41)]
WINDOWS = {"onset": 200, "post": 5000, "late": 2000}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def fields(row, names):
    require(type(row) is dict and set(row) == set(names.split()), "Unexpected fields")


def digest(value):
    require(
        type(value) is str and re.fullmatch("[a-f0-9]{64}", value),
        "Invalid SHA-256",
    )


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "Duplicate JSON key")
    return obj


def inspect_window(data, size):
    fields(data, "shared_samples rmse_mhz")
    n, errors = data["shared_samples"], data["rmse_mhz"]
    require(type(n) is int and 0 <= n <= size, "Invalid sample count")
    require(type(errors) is list and len(errors) == 17, "Expected seventeen errors")
    for error in errors:
        if n * 100 >= size * 95:
            require(
                type(error) in (int, float)
                and 0 <= error <= 2e9
                and math.isfinite(error),
                "Invalid RMSE",
            )
        else:
            require(error is None, "Score below support threshold")
    return n


def inspect(receipt, manifest):
    """Check syntax, pinned study identities and completeness. Never run a submission."""
    fields(receipt, "schema plan records")
    require(receipt["schema"] == "ofb-studio-review-v1", "Unknown review format")
    plan, rows = receipt["plan"], receipt["records"]
    require(type(plan) is dict, "Expected plan")
    accelerated = "kernel" in plan
    browser = "browser_runtime" in manifest
    if browser:
        require(plan.get("simulator") == manifest["studio_runtime"], "Wrong simulator")
    fields(
        plan,
        "protocol engine worker candidate pyodide blocks methods conditions studio"
        + (" kernel subspace" if accelerated else "")
        + (" simulator" if browser else ""),
    )
    protocol = "studio-web-v1" if "browser_runtime" in manifest else "panel-web-v1"
    require(
        plan["protocol"] == protocol
        and plan["engine"] == manifest["studies"]["panel-web-v1"],
        "Wrong engine or protocol",
    )
    require(
        plan["pyodide"] == "0.29.3"
        and plan["worker"] in manifest["assets"]
        and plan["worker"].startswith("research-worker."),
        "Wrong runtime",
    )
    if accelerated:
        require(
            plan["kernel"] == manifest["panel_kernel_sha256"]
            and plan["subspace"] == manifest["subspace_kernel_sha256"],
            "Wrong acceleration modules",
        )
    studio = plan["studio"]
    fields(studio, "language source_sha256 runtime_sha256 studio_sha256 review")
    lang = studio["language"]
    if browser and lang == "rust":
        example = manifest["browser_runtime"]["example"]
        require(
            plan["candidate"] == example["sha256"]
            and studio["source_sha256"] == example["source_sha256"],
            "Unrecognized Rust example",
        )
    require(
        lang in ("rust", "cpp", "python") and studio["review"] == "unverified",
        "Invalid method identity",
    )
    require(
        studio["runtime_sha256"] == manifest["studio_runtime"]
        and studio["studio_sha256"] == manifest["studio_sha256"],
        "Wrong Studio version",
    )
    digest(studio["source_sha256"])
    digest(plan["candidate"])
    if lang == "python":
        require(plan["candidate"] == studio["source_sha256"], "Source digest mismatch")
    methods = [*CONTROLS, "Python-v1" if lang == "python" else "Wasm-v1"]
    require(plan["methods"] == methods, "Wrong control order")
    ids, blocks = plan["conditions"], plan["blocks"]
    require(type(blocks) is int and blocks in (1, 10, 60), "Invalid repetitions")
    require(
        type(ids) is list
        and (ids == CONDITIONS or (len(ids) == 1 and ids[0] in CONDITIONS)),
        "Invalid panel",
    )
    require(type(rows) is list and len(rows) == len(ids) * blocks, "Incomplete study")
    failures = eligible = 0
    inputs = set()
    for index, row in enumerate(rows):
        fields(row, "case block input_sha256 failures onset post late")
        require(
            row["case"] == ids[index // blocks]
            and type(row["block"]) is int
            and row["block"] == index % blocks,
            "Unordered, duplicate or missing block",
        )
        digest(row["input_sha256"])
        inputs.add(row["input_sha256"])
        bad = row["failures"]
        require(
            type(bad) is list
            and all(x in methods for x in bad)
            and len(set(bad)) == len(bad),
            "Invalid failures",
        )
        failures += len(bad)
        counts = {k: inspect_window(row[k], n) for k, n in WINDOWS.items()}
        outside = counts["post"] - counts["onset"] - counts["late"]
        require(0 <= outside <= 2800, "Overlapping window counts disagree")
        if bad:
            require(counts["post"] == 0, "Failed method cannot have shared support")
        if counts["post"] >= 4750:
            eligible += 1
    return dict(
        status="unverified",
        language=lang,
        records=len(rows),
        distinct_inputs=len(inputs),
        eligible_post=eligible,
        failures=failures,
    )


def read(path, manifest):
    limit = 8 * 1024**2
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    require(len(raw) <= limit, "Receipt exceeds 8 MiB")
    data = json.loads(raw.decode("utf8"), object_pairs_hook=unique)
    return data, dict(inspect(data, manifest), file_sha256=sha256(raw).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument(
        "--site",
        type=Path,
        required=True,
        help="Trusted local studio directory",
    )
    parser.add_argument(
        "--rerun",
        type=Path,
        help="Second export from a controlled rerun",
    )
    args = parser.parse_args()
    try:
        manifest = json.loads((args.site / "manifest.json").read_bytes())
        first, report = read(args.receipt, manifest)
        if args.rerun:
            second, _ = read(args.rerun, manifest)
            require(
                first == second,
                "Different plan, input, failure, coverage or metric",
            )
            report["second_file_matches"] = True
    except (ValueError, KeyError, TypeError, OSError, RecursionError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
