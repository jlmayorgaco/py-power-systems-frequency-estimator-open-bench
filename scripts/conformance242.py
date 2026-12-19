"""Local C ABI conformance preview for trusted native and bounded Wasm candidates."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys


def fixtures():
    t = [i / 1000 for i in range(250)]
    result = {
        "constant": {"time": t, "voltage": [1.0] * len(t)},
        "causal": {
            "time": t,
            "voltage": [math.sin(2 * math.pi * 50 * x + 0.3) for x in t],
        },
        "delayed": {
            "time": t,
            "voltage": [0.0] * 100
            + [math.sin(2 * math.pi * 60 * x + 0.2) for x in t[100:]],
        },
        "invalid": {
            "time": [0.0, 0.001, 0.002, 0.002, 0.003],
            "voltage": [1.0, -1.0, 1.0, 1.0, 1.0],
        },
    }
    result["causal_prefix"] = {k: v[:125] for k, v in result["causal"].items()}
    result["causal_after_reset"] = result["causal"]
    return result


def validate_input(record):
    t, v = record["time"], record["voltage"]
    if not isinstance(t, list) or not isinstance(v, list) or len(t) != len(v) or not t:
        raise ValueError("Expected equally sized nonempty time and voltage vectors")
    if any(type(x) not in (float, int) or not math.isfinite(x) for x in [*t, *v]):
        raise ValueError("Expected finite scalar inputs")


def native_worker(path):
    lib = ctypes.CDLL(str(Path(path).resolve()))
    lib.version.restype = ctypes.c_int
    lib.reset.restype = None
    lib.step.argtypes = (ctypes.c_double, ctypes.c_double)
    lib.step.restype = ctypes.c_double
    if lib.version() != 1:
        raise ValueError("Unsupported ABI")
    results = {}
    for name, r in json.load(sys.stdin).items():
        validate_input(r)
        lib.reset()
        values = [lib.step(v, t) for v, t in zip(r["voltage"], r["time"], strict=True)]
        results[name] = [x if math.isfinite(x) else None for x in values]
    print(json.dumps(results, allow_nan=False))


def preview(native, wasm, out):
    data = fixtures()
    root = Path(__file__).resolve().parents[1]
    # Separate processes enforce a wall-clock limit even if candidate code loops.
    native_run = subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.conformance242",
            "--native-worker",
            str(native.resolve()),
        ],
        input=json.dumps(data),
        text=True,
        capture_output=True,
        timeout=10,
        check=True,
    )
    js = """
require(process.argv[1]);
const fs = require('fs');
(async () => {
 const c = await createCandidate(fs.readFileSync(process.argv[2]));
 const data = JSON.parse(fs.readFileSync(0,'utf8')), result = {};
 for (const [name,r] of Object.entries(data)) {
   if (r.time.length !== r.voltage.length || !r.time.length) throw Error('dimensions');
   c.reset();
   result[name] = r.time.map((t,i) => {
     const x = c.step(r.voltage[i],t); return Number.isFinite(x) ? x : null;
   });
 }
 console.log(JSON.stringify(result));
})().catch(e=>{console.error(e);process.exit(1)});
"""
    wasm_run = subprocess.run(
        ["node", "-e", js, str(root / "web/lab/candidate.js"), str(wasm.resolve())],
        input=json.dumps(data),
        text=True,
        capture_output=True,
        timeout=10,
        check=True,
    )
    a, b = json.loads(native_run.stdout), json.loads(wasm_run.stdout)
    for name in data:
        if len(a[name]) != len(b[name]):
            raise ValueError("Output dimensions differ")
        for x, y in zip(a[name], b[name], strict=True):
            if (x is None) != (y is None) or (x is not None and abs(x - y) > 1e-9):
                raise ValueError(f"Parity failure in {name}")
    if any(x is not None for x in a["constant"]) or any(
        x is not None for x in a["invalid"]
    ):
        raise ValueError("Constant or invalid fixture unexpectedly produced a value")
    for name, target in (("causal", 50), ("delayed", 60)):
        finite = [x for x in a[name] if x is not None]
        if not finite or max(abs(x - target) for x in finite[-50:]) > 0.2:
            raise ValueError(f"Frequency oracle failed for {name}")
    if (
        a["causal_prefix"] != a["causal"][:125]
        or a["causal_after_reset"] != a["causal"]
    ):
        raise ValueError("Candidate is noncausal or reset retained state")
    out.mkdir(parents=True, exist_ok=False)
    (out / "inputs.json").write_text(json.dumps(data), encoding="utf8")
    (out / "outputs.json").write_text(json.dumps(a, allow_nan=False), encoding="utf8")
    manifest = dict(
        abi=1,
        tolerance_hz=1e-9,
        input_sha256=hashlib.sha256((out / "inputs.json").read_bytes()).hexdigest(),
        native_sha256=hashlib.sha256(native.read_bytes()).hexdigest(),
        wasm_sha256=hashlib.sha256(wasm.read_bytes()).hexdigest(),
        fixtures=list(data),
    )
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--native-worker", type=Path)
    parser.add_argument("--native", type=Path)
    parser.add_argument("--wasm", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.native_worker:
        native_worker(args.native_worker)
    elif args.native and args.wasm and args.output:
        preview(args.native, args.wasm, args.output)
    else:
        parser.error("--native, --wasm and --output are required")
