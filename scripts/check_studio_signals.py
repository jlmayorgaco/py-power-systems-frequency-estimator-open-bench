"""Compare F01-F40 WASM output to the Python panel oracle over 60 blocks.

Usage: python scripts/check_studio_signals.py PATH_TO_SIGNALS_WASM
Node supplies env.sin/cos/exp imports. Results and hashes are accumulated by
block, so memory stays bounded independently of the 40x60x8001 dataset size.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

import numpy as np

ORACLE = runpy.run_path(
    str(
        Path(__file__).resolve().parents[1]
        / "src/openfreqbench/application/panel_signals.py",
    ),
)
PRIMARY = ORACLE["PRIMARY"]
draws = ORACLE["_draws"]
generate = ORACLE["generate"]
N = 8001
BLOCKS = 60
ATOL = 2e-12
RTOL = 2e-12
RUNNER = r"""const fs=require('fs');
const wasm=process.argv[2], input=process.argv[3], output=process.argv[4];
(async()=>{
 const bytes=fs.readFileSync(wasm);
 const {instance}=await WebAssembly.instantiate(bytes,{env:{sin:Math.sin,cos:Math.cos,exp:Math.exp,sqrt:Math.sqrt,sample(){throw Error('unexpected guest call')}}});
 const x=instance.exports, memory=x.memory;
 if(!x.signal_buffer||!x.signal_generate||!memory) throw Error('missing WASM exports');
 const raw=fs.readFileSync(input); const vals=new Float64Array(raw.buffer,raw.byteOffset,raw.byteLength/8);
 const p=x.signal_buffer()>>>0, n=8001, view=new Float64Array(memory.buffer,p,n*3);
 view.set(vals.subarray(1),0);
 const chunks=[];
 for(let id=1;id<=40;id++) {
   if(x.signal_generate(id,vals[0])!==1) throw Error('generation rejected '+id);
   chunks.push(Buffer.from(new Uint8Array(memory.buffer,p+n*8,n*8)));
   chunks.push(Buffer.from(new Uint8Array(memory.buffer,p+n*16,n*8)));
 }
 view[0]=NaN;
 if(x.signal_generate(1,vals[0])!==0) throw Error('non-finite noise was accepted');
 fs.writeFileSync(output,Buffer.concat(chunks));
})().catch(e=>{console.error(e);process.exit(1)});"""


def main(path: str) -> None:
    wasm = Path(path).resolve()
    voltage_expected_hash = hashlib.sha256()
    voltage_actual_hash = hashlib.sha256()
    reference_expected_hash = hashlib.sha256()
    reference_actual_hash = hashlib.sha256()
    max_voltage_error = 0.0
    max_reference_error = 0.0

    with tempfile.TemporaryDirectory(prefix="ofb-waves-") as td:
        inp, out, js = (Path(td) / n for n in ("block.bin", "actual.bin", "runner.cjs"))
        js.write_text(RUNNER, encoding="utf-8")
        for block in range(BLOCKS):
            phi, noise = draws(2091217, block, "white")
            if not np.isfinite(noise).all():
                raise AssertionError(f"oracle noise is non-finite at block {block}")
            np.concatenate(([phi], noise)).astype("<f8").tofile(inp)
            run = subprocess.run(
                ["node", str(js), str(wasm), str(inp), str(out)],
                capture_output=True,
                text=True,
            )
            if run.returncode:
                raise RuntimeError(
                    f"Node WASM runner failed at block {block}: {run.stderr.strip()}",
                )
            actual = np.fromfile(out, dtype="<f8").reshape(len(PRIMARY), 2, N)
            for case_index, name in enumerate(PRIMARY):
                time, voltage, reference, returned_phi = generate(name, block)
                if (
                    len(time) != N
                    or len(voltage) != N
                    or len(reference) != N
                    or returned_phi != phi
                ):
                    raise AssertionError(
                        f"oracle shape/phase mismatch for {name}, block {block}",
                    )
                got_voltage, got_reference = actual[case_index]
                for label, want, got, digest_want, digest_got in (
                    (
                        "voltage",
                        voltage,
                        got_voltage,
                        voltage_expected_hash,
                        voltage_actual_hash,
                    ),
                    (
                        "reference",
                        reference,
                        got_reference,
                        reference_expected_hash,
                        reference_actual_hash,
                    ),
                ):
                    if not np.isfinite(got).all():
                        raise AssertionError(
                            f"non-finite {label} output for {name}, block {block}",
                        )
                    delta = np.abs(want - got)
                    allowed = ATOL + RTOL * np.abs(want)
                    bad = delta > allowed
                    if bad.any():
                        sample = int(np.argmax(delta))
                        raise AssertionError(
                            f"{label} mismatch for {name}, block {block}, sample {sample}: "
                            f"abs={delta[sample]:.3g}, allowed={allowed[sample]:.3g}",
                        )
                    if label == "voltage":
                        max_voltage_error = max(max_voltage_error, float(delta.max()))
                    else:
                        max_reference_error = max(
                            max_reference_error,
                            float(delta.max()),
                        )
                    digest_want.update(np.asarray(want, dtype="<f8").tobytes())
                    digest_got.update(np.asarray(got, dtype="<f8").tobytes())

    print(
        f"voltage: sha256 oracle={voltage_expected_hash.hexdigest()} "
        f"wasm={voltage_actual_hash.hexdigest()} max_abs={max_voltage_error:.3g} "
        f"atol={ATOL:g} rtol={RTOL:g}",
    )
    print(
        f"reference: sha256 oracle={reference_expected_hash.hexdigest()} "
        f"wasm={reference_actual_hash.hexdigest()} max_abs={max_reference_error:.3g} "
        f"atol={ATOL:g} rtol={RTOL:g}",
    )
    print(
        f"PASS: {len(PRIMARY)} cases x {BLOCKS} blocks x {N} samples; non-finite noise rejected",
    )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
