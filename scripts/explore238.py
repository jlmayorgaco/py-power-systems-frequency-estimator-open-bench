"""Render a local, offline catalog explorer from reviewed reductions and block 0."""

import argparse
from base64 import b64encode
import csv
from hashlib import sha256
import json
from pathlib import Path
import shutil

import numpy as np

SOURCE = Path(__file__).resolve().parents[1]


def require(flag):
    if not flag:
        raise ValueError("Incomplete or mismatched qualification report")


def trace(path, identity, name, methods):
    require(
        sha256(path.read_bytes()).hexdigest()
        == path.with_suffix(".sha256").read_text().strip(),
    )
    with np.load(path, allow_pickle=False) as data:
        require(
            str(data["identity"]) == identity
            and str(data["scenario"]) == name
            and int(data["block"]) == 0,
        )
        status = json.loads(str(data["methods"]))
        require([m["name"] for m in status] == methods)
        v, r, y = data["voltage"], data["reference"], data["hz"]
        require(
            v.shape == r.shape
            and y.shape == (len(methods), len(v))
            and len(v) in (8000, 8001),
        )

        def pack(x):
            return b64encode(np.ascontiguousarray(x, dtype="<f8").tobytes()).decode(
                "ascii",
            )

        return dict(
            input_id=str(data["input_id"]),
            status=[m["status"] for m in status],
            samples=[pack(x) for x in (v, r, *y)],
        )


def render(evidence, results, out):
    profile = json.loads((SOURCE / "docs/next/protocols/catalog238.json").read_bytes())
    names = sorted(profile["scenarios"])
    methods = sorted(profile["methods"]) + profile["variants"]
    windows = list(profile["windows"])
    audit = json.loads((results / "audit.json").read_bytes())
    complete = json.loads((evidence / "complete.json").read_bytes())
    require(
        audit["records"] == complete["records"] == 558
        and audit["identity"] == complete["identity"],
    )
    with (results / "cells.csv").open(encoding="utf8", newline="") as f:
        rows = list(csv.DictReader(f))
    require(len(rows) == len(names) * len(methods) * len(windows) * 2)
    require(
        {(r["scenario"], r["method"], r["budget"], r["window"]) for r in rows}
        == {
            (n, m, b, w)
            for n in names
            for m in methods
            for b in ("short", "long")
            for w in windows
        },
    )
    out.mkdir(parents=True, exist_ok=False)
    view = SOURCE / "web/catalog"
    for asset in ("index.html", "plot.js", "report.css"):
        shutil.copyfile(view / asset, out / asset)
    for file in ("cells.csv", "strata.csv", "sensitivity.csv"):
        shutil.copyfile(results / file, out / file)
    for i, name in enumerate(names):
        item = profile["scenarios"][name]
        obj = None
        if item["reference_kind"] == "analytic":
            obj = trace(
                evidence / "traces" / f"{name}-00.npz",
                audit["identity"],
                name,
                methods,
            )
        # Fixed numeric filenames and external JSON literals avoid HTML interpolation.
        (out / f"case-{i}.js").write_text(
            "show(" + str(i) + "," + json.dumps(obj) + ")",
            encoding="ascii",
        )
    model = dict(names=names, methods=methods, windows=windows, rows=rows)
    (out / "catalog.js").write_text(
        "const DATA=" + json.dumps(model, separators=(",", ":")),
        encoding="ascii",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for flag in ("evidence", "results", "output"):
        p.add_argument("--" + flag, type=Path, required=True)
    args = p.parse_args()
    render(args.evidence, args.results, args.output)
