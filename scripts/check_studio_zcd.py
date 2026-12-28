"""Check Rust ZCD against the checksum-pinned P03 estimator.

Pass the exact studio.*.wasm path from the static build. See BROWSER362.md.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import types
import zipfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
P03_ZIP = ROOT / "web/panel/p03-source.zip"
P03_SHA256 = "36b4c285c2f6325dfe3294e95c65aa6f0d494bf7619f233eed990ca824454e6f"
ORACLE = runpy.run_path(str(ROOT / "src/openfreqbench/application/panel_signals.py"))
PRIMARY = ORACLE["PRIMARY"]
generate = ORACLE["generate"]
N = 8001
BLOCKS = 60
ATOL = 1e-10
RTOL = 1e-12
RUNNER = r"""const fs=require('fs');
const wasm=process.argv[2], input=process.argv[3], output=process.argv[4];
(async()=>{
 const bytes=fs.readFileSync(wasm);
 const {instance}=await WebAssembly.instantiate(bytes,{env:{sin:Math.sin,cos:Math.cos,exp:Math.exp,sqrt:Math.sqrt,sample(){throw Error('unexpected guest call')}}});
 const x=instance.exports;
 if(!x.zcd_buffer||!x.zcd_estimate||!x.memory) throw Error('missing ZCD WASM exports');
 const raw=fs.readFileSync(input); const values=new Float64Array(raw.buffer,raw.byteOffset,raw.byteLength/8);
 const p=x.zcd_buffer()>>>0, n=8001, view=new Float64Array(x.memory.buffer,p,n*2);
 const dt=values[0], nominal=values[1], chunks=[];
 for(let id=0;id<40;id++) {
   view.set(values.subarray(2+id*n,2+(id+1)*n),0);
   if(x.zcd_estimate(nominal,dt)!==1) throw Error('ZCD rejected row '+id);
   chunks.push(Buffer.from(new Uint8Array(x.memory.buffer,p+n*8,n*8)));
 }
 view[0]=NaN;
 if(x.zcd_estimate(nominal,dt)!==0) throw Error('ZCD accepted non-finite input');
 fs.writeFileSync(output,Buffer.concat(chunks));
})().catch(e=>{console.error(e);process.exit(1)});"""


def main(wasm_path: str) -> None:
    source_hash = hashlib.sha256(P03_ZIP.read_bytes()).hexdigest()
    if source_hash != P03_SHA256:
        raise ValueError(f"P03 source ZIP checksum mismatch: {source_hash}")
    with zipfile.ZipFile(P03_ZIP) as archive:
        specs = json.loads(archive.read("specs.json"))
    zcd_spec = next(row for row in specs if row["estimator"] == "ZCD")
    nominal = float(zcd_spec["defaults"]["nominal_f"])
    sys.path.insert(0, str(P03_ZIP))
    numba_stub = types.ModuleType("numba")
    numba_stub.njit = numba_stub.jit = lambda *args, **kwargs: (
        args[0] if args and callable(args[0]) else lambda function: function
    )
    numba_stub.prange = range
    missing = object()
    previous_numba = sys.modules.get("numba", missing)
    sys.modules["numba"] = numba_stub
    try:
        from estimators.zcd import ZCDEstimator
    finally:
        sys.path.remove(str(P03_ZIP))
        if previous_numba is missing:
            sys.modules.pop("numba", None)
        else:
            sys.modules["numba"] = previous_numba

    wasm = Path(wasm_path).resolve()
    expected_hash = hashlib.sha256()
    actual_hash = hashlib.sha256()
    max_error = 0.0
    compared = 0
    with tempfile.TemporaryDirectory(prefix="ofb-zcd-") as td:
        inp, out, js = (
            Path(td) / n for n in ("signals.bin", "actual.bin", "runner.cjs")
        )
        js.write_text(RUNNER, encoding="utf-8")
        for block in range(BLOCKS):
            times_and_signals = []
            expected = []
            dt = None
            for case in PRIMARY:
                time, voltage, _, _ = generate(case, block)
                if (
                    time.shape != (N,)
                    or voltage.shape != (N,)
                    or not np.isfinite(voltage).all()
                ):
                    raise AssertionError(f"invalid P03 input for {case}, block {block}")
                current_dt = float(time[1] - time[0])
                if dt is None:
                    dt = current_dt
                elif current_dt != dt:
                    raise AssertionError("P03 panel dt changed between cases")
                reference = ZCDEstimator(nominal_f=nominal).estimate(
                    time.copy(),
                    voltage.copy(),
                )
                expected.append(reference)
                times_and_signals.append(voltage)
            packed = np.concatenate(
                ([dt, nominal], np.asarray(times_and_signals).ravel()),
            )
            packed.astype("<f8").tofile(inp)
            run = subprocess.run(
                ["node", str(js), str(wasm), str(inp), str(out)],
                capture_output=True,
                text=True,
            )
            if run.returncode:
                raise RuntimeError(
                    f"Node ZCD runner failed at block {block}: {run.stderr.strip()}",
                )
            actual = np.fromfile(out, dtype="<f8").reshape(len(PRIMARY), N)
            for case_index, case in enumerate(PRIMARY):
                want, got = expected[case_index], actual[case_index]
                want_mask, got_mask = np.isfinite(want), np.isfinite(got)
                if not np.array_equal(want_mask, got_mask):
                    sample = int(np.flatnonzero(want_mask != got_mask)[0])
                    raise AssertionError(
                        f"finite mask mismatch {case}, block {block}, sample {sample}",
                    )
                delta = np.abs(want[want_mask] - got[got_mask])
                allowed = ATOL + RTOL * np.abs(want[want_mask])
                if np.any(delta > allowed):
                    finite_indices = np.flatnonzero(want_mask)
                    j = int(np.argmax(delta))
                    raise AssertionError(
                        f"trace mismatch {case}, block {block}, sample {finite_indices[j]}: "
                        f"abs={delta[j]:.3g}, allowed={allowed[j]:.3g}",
                    )
                max_error = max(max_error, float(delta.max(initial=0.0)))
                compared += int(want_mask.sum())
                expected_hash.update(np.asarray(want, dtype="<f8").tobytes())
                actual_hash.update(np.asarray(got, dtype="<f8").tobytes())
    print(f"p03_zip_sha256={source_hash} nominal_hz={nominal} dt_s={dt}")
    print(
        f"trace sha256 oracle={expected_hash.hexdigest()} wasm={actual_hash.hexdigest()}",
    )
    print(f"mask exact: {len(PRIMARY)}x{BLOCKS} records; finite samples={compared}")
    print(f"max_abs={max_error:.3g} atol={ATOL:g} rtol={RTOL:g}")
    print(f"PASS: {len(PRIMARY)} cases x {BLOCKS} blocks x {N} samples")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
