"""Independently rescore the exploratory 241-v1 post-event sample grid."""

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import re

ENGINE = "d9f6423c841381c26f08747358d160fd43dd70fe905da81519d1a2d9a5eecc83"
CONTROLS = ["ZeroCrossing", "EKF_Freq"]
MAX_INPUT_BYTES = 64 * 1024**2


def require(condition):
    if not condition:
        raise ValueError("Inconsistent 241-v1 evidence")


def number(x):
    try:
        return type(x) in (float, int) and math.isfinite(x) and abs(x) <= 1e6
    except OverflowError:
        return False


def unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("Duplicate JSON key")
        obj[key] = value
    return obj


def decode(raw):
    def invalid(_value):
        raise ValueError("Non-finite JSON number")

    def finite_float(value):
        result = float(value)
        if not math.isfinite(result):
            invalid(value)
        return result

    return json.loads(
        raw,
        object_pairs_hook=unique,
        parse_constant=invalid,
        parse_float=finite_float,
    )


def verify(data):
    require(
        isinstance(data, dict)
        and set(data)
        == {
            "protocol",
            "scope",
            "total",
            "scenario",
            "methods",
            "spec",
            "candidate",
            "engine",
            "complete",
            "trials",
        },
    )
    require(
        data["engine"] == ENGINE
        and data["protocol"] == "241-v1"
        and data["scope"] == "exploratory",
    )
    n = data["total"]
    require(type(n) is int and n in (1, 10, 60, 120))
    scenario = data["scenario"]
    require(scenario in ("ramp", "sag", "jump"))
    methods = data["methods"]
    spec, wasm = data["spec"], data["candidate"]
    if spec is not None:
        require(
            set(spec) == {"delay", "hz"}
            and number(spec["hz"])
            and 40 <= spec["hz"] <= 80,
        )
        require(
            type(spec["delay"]) is int and 0 <= spec["delay"] <= 800 and wasm is None,
        )
        require(methods == [*CONTROLS, "Constant"])
    elif wasm is not None:
        require(
            isinstance(wasm, str)
            and re.fullmatch("[0-9a-f]{64}", wasm)
            and methods == [*CONTROLS, "Wasm-v1"],
        )
    else:
        require(methods == CONTROLS)
    trials = data["trials"]
    require(
        isinstance(trials, list)
        and 0 < len(trials) <= n
        and data["complete"] is (len(trials) == n),
    )
    last = -1
    kept = []
    for trial in trials:
        require(set(trial) == {"id", "samples", "score"})
        require(type(trial["id"]) is int and last < trial["id"] < n)
        last = trial["id"]
        rows = trial["samples"]
        require(isinstance(rows, list) and len(rows) == len(methods))
        for row in rows:
            require(
                isinstance(row, list)
                and len(row) == 5000
                and all(x is None or number(x) for x in row),
            )
        if spec is not None:
            require(all(x == spec["hz"] for x in rows[-1]))
        common = [
            i
            for i, values in enumerate(zip(*rows, strict=True), 1)
            if None not in values
        ]
        score = trial["score"]
        require(
            isinstance(score, dict)
            and set(score) == {"valid", "shared", "rmse"}
            and type(score["shared"]) is int
            and score["shared"] == len(common),
        )
        valid = score["valid"]
        expected_valid = [sum(x is not None for x in row) for row in rows]
        require(
            isinstance(valid, list)
            and len(valid) == len(methods)
            and all(type(count) is int and 0 <= count <= 5000 for count in valid)
            and valid == expected_valid,
        )
        if len(common) < 4750:
            require(score["rmse"] == [None] * len(methods))
            continue

        def truth(i, case=scenario):
            return 60 - 2 * i / 10000 if case == "ramp" else 60

        values = [
            math.sqrt(
                math.fsum((row[i - 1] - truth(i)) ** 2 for i in common) / len(common),
            )
            for row in rows
        ]
        for got, want in zip(score["rmse"], values, strict=True):
            require(
                number(got) and math.isclose(got, want, rel_tol=1e-11, abs_tol=1e-12),
            )
        kept.append(values)
    means = (
        [math.fsum(col) / len(kept) for col in zip(*kept, strict=True)] if kept else []
    )
    return dict(
        complete=data["complete"],
        eligible=len(kept),
        missing=n - len(trials),
        withheld=len(trials) - len(kept),
        methods=methods,
        rmse_hz=means,
        delta_hz=[x - means[0] for x in means],
        verification="rescore-only",
    )


def draft(data, output, license_id):
    """Print an opt-in preview for the second Q1 control. Never submit it."""
    summary = verify(data)
    require(
        summary["complete"]
        and summary["eligible"] == data["total"]
        and data["methods"] == CONTROLS,
    )
    blocks = []
    for trial in data["trials"]:
        common = [
            i
            for i, pair in enumerate(zip(*trial["samples"], strict=True))
            if None not in pair
        ]
        ramp = data["scenario"] == "ramp"
        ss = math.fsum(
            (trial["samples"][1][i] - (60 - 2 * (i + 1) / 10000 if ramp else 60)) ** 2
            for i in common
        )
        blocks.append(dict(count=len(common), squared_error_sum=ss))
    protocol = "lab241-pooled-" + data["scenario"]
    evidence = dict(
        schema="scores243-v1",
        protocol=protocol,
        engine=ENGINE,
        blocks=blocks,
    )
    content = json.dumps(evidence, sort_keys=True, separators=(",", ":")).encode()
    key = sha256(content).hexdigest()
    score = math.sqrt(
        math.fsum(b["squared_error_sum"] for b in blocks)
        / sum(b["count"] for b in blocks),
    )
    manifest = dict(
        schema="review243-v1",
        id=key,
        domain="analytical",
        protocol=protocol,
        engine=ENGINE,
        method="ekf_freq",
        version="q1",
        evidence_id=key,
        evidence_sha256=key,
        rmse_hz=score,
        license=license_id,
        failures=0,
        contact_consent=False,
        publication_consent=False,
    )
    output.mkdir(parents=True, exist_ok=False)
    evidence_dir = output / "evidence"
    evidence_dir.mkdir()
    (evidence_dir / (key + ".json")).write_bytes(content)
    (output / "manifest.json").write_text(
        json.dumps(manifest, indent=2),
        encoding="utf8",
    )
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument(
        "--draft",
        type=Path,
        help="Create a private, unsigned pooled-score preview",
    )
    parser.add_argument(
        "--license",
        choices=["CC0-1.0", "CC-BY-4.0", "MIT", "Apache-2.0"],
    )
    args = parser.parse_args()
    if bool(args.draft) != bool(args.license):
        parser.error("Specify --license and --draft together")
    if args.file.is_symlink() or not args.file.is_file():
        parser.error("Evidence must be a regular local file")
    if args.file.stat().st_size > MAX_INPUT_BYTES:
        parser.error("Evidence exceeds 64 MiB")
    with args.file.open("rb") as stream:
        raw = stream.read(MAX_INPUT_BYTES + 1)
    if len(raw) > MAX_INPUT_BYTES:
        parser.error("Evidence exceeds 64 MiB")
    data = decode(raw)
    print(
        json.dumps(
            draft(data, args.draft, args.license) if args.draft else verify(data),
            indent=2,
        ),
    )
