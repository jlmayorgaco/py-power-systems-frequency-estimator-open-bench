"""Independent NumPy parity check for the P03 scorer ABI.

Pass either --wasm score.wasm or a native shared library. Expected values are
computed with NumPy without importing the production Python scorer.
"""

from __future__ import annotations

import argparse
import ctypes
import json
from pathlib import Path
import subprocess
import tempfile

import numpy as np

N = 8001
WIDTH = 17
KEYS = (
    "pre_shared",
    "pre_coverage",
    "pre",
    "onset_shared",
    "onset_coverage",
    "onset",
    "early_shared",
    "early",
    "recovery_shared",
    "recovery",
    "late_shared",
    "late",
    "post_shared",
    "post_coverage",
    "post",
    "startup_shared",
    "startup_coverage",
    "startup_mhz",
    "peak_mhz",
    "bias_mhz",
    "exposure_ms",
    "recovery_ms",
    "acquisition_ms",
)


def reference(rows: np.ndarray) -> np.ndarray:
    """Compute metric-major 23x17 results from reference + method rows."""
    methods = rows.shape[0] - 1
    out = np.full((23, WIDTH), np.nan)
    windows = (
        (2800, 3000, 0, 1, 2),
        (3001, 3201, 3, 4, 5),
        (3201, 4001, 6, None, 7),
        (4001, 6001, 8, None, 9),
        (6001, 8001, 10, None, 11),
        (3001, 8001, 12, 13, 14),
        (0, 2000, 15, 16, 17),
    )
    for start, stop, shared_key, coverage_key, score_key in windows:
        ref = rows[0, start:stop]
        estimates = rows[1:, start:stop]
        valid = np.isfinite(estimates) & np.isfinite(ref)[None, :]
        shared = np.all(valid, axis=0)
        fraction = np.mean(shared)
        out[shared_key, :methods] = fraction
        if coverage_key is not None:
            out[coverage_key, :methods] = np.mean(valid, axis=1)
        if fraction >= 0.95:
            err = estimates[:, shared] - ref[shared]
            out[score_key, :methods] = np.sqrt(np.mean(err * err, axis=1)) * 1000
    start, stop = 3001, 8001
    ref = rows[0, start:stop]
    estimates = rows[1:, start:stop]
    valid = np.isfinite(estimates) & np.isfinite(ref)[None, :]
    shared = np.all(valid, axis=0)
    if np.mean(shared) >= 0.95:
        err = estimates[:, shared] - ref[shared]
        out[18, :methods] = np.max(np.abs(err), axis=1) * 1000
        out[19, :methods] = np.mean(err, axis=1) * 1000
        out[20, :methods] = np.count_nonzero(np.abs(err) > 0.5 + 1e-12, axis=1) * 0.1
        # Recovery is measured on original sample locations; a missing value
        # interrupts the consecutive in-band run.
        for method in range(methods):
            in_band = shared & (np.abs(estimates[method] - ref) <= 0.1 + 1e-12)
            hits = np.flatnonzero(
                np.convolve(
                    in_band.astype(np.int16),
                    np.ones(200, dtype=np.int16),
                    "valid",
                )
                == 200,
            )
            if hits.size:
                out[21, method] = (start + hits[0] - 3000) * 1000.0 / 10000.0
    for method in range(methods):
        finite = np.flatnonzero(np.isfinite(rows[method + 1]))
        if finite.size:
            out[22, method] = finite[0] * 1000.0 / 10000.0
    return out


def cases() -> dict[str, np.ndarray]:
    t = np.arange(N, dtype=float) / 10000
    ref = 60 + 0.2 * np.sin(t * 7)
    result = {}
    # Exercise all advertised counts and normal metrics.
    for count in (1, 2, 16, 17):
        rows = np.tile(ref, (count + 1, 1))
        rows[1:] += np.arange(1, count + 1)[:, None] * 0.0002
        result[f"dense-{count}"] = rows
    # Shared-support threshold, marginal coverage, leading NaNs, and gaps that
    # break the 200 consecutive sample recovery dwell.
    rows = np.tile(ref, (4, 1))
    rows[1] += 0.00005
    rows[2] += 0.00015
    rows[3] += 0.00005
    rows[1, :11] = np.nan
    rows[2, 4000:4250] = np.nan
    rows[3, 5000:5001] = np.nan
    rows[3, 3200:3600] += 0.0002
    result["mixed-support"] = rows
    # The omitted interval is inside the recovery window, outside onset/late.
    # Losing one more sample there must withhold post scores for every method.
    for count in (2, 16, 17):
        for gap in (250, 251):
            rows = np.tile(ref, (count + 1, 1))
            rows[1, 4001:4251] += 1.0
            rows[-1, 4001 : 4001 + gap] = np.nan
            result[f"support-{count}-{gap}"] = rows

    for count in (16, 17):
        rows = np.tile(ref, (count + 1, 1))
        rows[-1] = np.nan
        result[f"failed-{count}"] = rows
        rows = np.tile(ref, (count + 1, 1))
        rows[1:] = np.nan
        result[f"empty-{count}"] = rows

        # 199 good samples, then one missing at the end of onset and one
        # at the start of early. Recovery needs 200 new consecutive samples.
        rows = np.tile(ref, (count + 1, 1))
        rows[-1, 3200:3202] = np.nan
        result[f"boundary-{count}"] = rows
    # Inclusive recovery threshold and strict exposure threshold, including
    # a missing sample that interrupts a later otherwise in-band run.
    rows = np.tile(60.0, (3, N))
    rows[1, 3001:3201] += 0.1
    rows[1, 3300:3500] += 0.1
    rows[1, 3400] = np.nan
    rows[1, 4000] += 0.5
    rows[1, 4001] += 0.5000001
    rows[2, 3001:3201] += 0.10000001
    result["thresholds"] = rows
    # Preserve panel.py's division order for acquisition/recovery conversion;
    # 3 samples distinguishes index * 1000 / 10000 from index * 0.1.
    rows = np.tile(ref, (18, 1))
    rows[1, :3] = np.nan
    rows[1, 3001:3003] += 0.2
    result["three-samples"] = rows
    return result


def verify_acceptance(results: dict[str, np.ndarray]) -> None:
    """Pin edge behavior independently of the NumPy oracle."""
    for count in (16, 17):
        scored = results[f"support-{count}-250"]
        assert np.all(scored[12, :count] == 0.95)
        # The first method's 1 Hz errors all fall outside the shared mask.
        assert np.all(scored[14, :count] == 0)
        withheld = results[f"support-{count}-251"]
        assert np.all(withheld[12, :count] == 4749 / 5000)
        assert np.all(np.isnan(withheld[14, :count]))
        assert np.all(withheld[[5, 11], :count] == 0)
        for kind in ("failed", "empty"):
            failed = results[f"{kind}-{count}"]
            assert np.all(failed[[0, 3, 6, 8, 10, 12, 15], :count] == 0)
            assert np.all(
                np.isnan(failed[[2, 5, 7, 9, 11, 14, 17, 18, 19, 20, 21], :count]),
            )
            missing = count - 1 if kind == "failed" else 0
            assert np.all(np.isnan(failed[22, missing:count]))
            assert np.all(failed[22, :missing] == 0)
        boundary = results[f"boundary-{count}"]
        assert boundary[3, 0] == 199 / 200 and boundary[6, 0] == 799 / 800
        assert np.all(boundary[21, :count] == 20.2)
    assert np.all(results["three-samples"][[21, 22], 0] == 0.3)


def native_results(
    library: Path,
    test_cases: dict[str, np.ndarray],
) -> list[np.ndarray]:
    lib = ctypes.CDLL(str(library.resolve()))
    lib.score_buffer.restype = ctypes.POINTER(ctypes.c_double)
    lib.score_output.restype = ctypes.POINTER(ctypes.c_double)
    lib.score_compute.argtypes = [ctypes.c_uint32]
    lib.score_compute.restype = ctypes.c_int
    buf = lib.score_buffer()
    output = lib.score_output()
    results = []
    for case_no, rows in test_cases.items():
        methods = rows.shape[0] - 1
        for row in range(methods + 1):
            for sample in range(N):
                buf[row * N + sample] = rows[row, sample]
        assert lib.score_compute(methods) == 1
        got = (
            np.ctypeslib.as_array(output, shape=(23 * WIDTH,)).copy().reshape(23, WIDTH)
        )
        expected = reference(rows)
        np.testing.assert_allclose(
            got,
            expected,
            rtol=3e-12,
            atol=3e-10,
            equal_nan=True,
            err_msg=f"score parity case {case_no}",
        )
        results.append(got)
    assert lib.score_compute(0) == 0 and lib.score_compute(18) == 0
    verify_acceptance(dict(zip(test_cases, results, strict=True)))
    return results


def wasm_results(
    wasm: Path,
    test_cases: dict[str, np.ndarray],
    node: str,
) -> list[np.ndarray]:
    # JSON nulls represent NaNs in the transfer file; the Node harness restores
    # them before writing the exact 18 x 8001 f64 input area.
    payload = [
        [
            [float(value) if np.isfinite(value) else None for value in row]
            for row in rows
        ]
        for rows in test_cases.values()
    ]
    harness = r"""
const fs = require('node:fs');
(async () => {
  const wasmPath = process.argv[2];
  const inputPath = process.argv[3];
  const cases = JSON.parse(fs.readFileSync(inputPath, 'utf8'));
  const { instance } = await WebAssembly.instantiate(fs.readFileSync(wasmPath), {
    env: { sin: Math.sin, cos: Math.cos, exp: Math.exp, sqrt: Math.sqrt, sample(){throw Error('unexpected guest call')} },
  });
  const e = instance.exports;
  const inputPtr = e.score_buffer();
  const outputPtr = e.score_output();
  const n = 8001, width = 17, inputRows = 18, outputLength = 23 * width;
  const results = [];
  for (const rows of cases) {
    const input = new Float64Array(e.memory.buffer, inputPtr, inputRows * n);
    input.fill(Number.NaN);
    for (let r = 0; r < rows.length; r++) {
      for (let i = 0; i < n; i++) input[r * n + i] = rows[r][i] === null ? Number.NaN : rows[r][i];
    }
    if (e.score_compute(rows.length - 1) !== 1) throw new Error('score_compute rejected valid count');
    const output = new Float64Array(e.memory.buffer, outputPtr, outputLength);
    results.push(Array.from(output, x => Number.isFinite(x) ? x : null));
  }
  if (e.score_compute(0) !== 0 || e.score_compute(18) !== 0) throw new Error('invalid counts accepted');
  process.stdout.write(JSON.stringify(results));
})().catch(error => { console.error(error); process.exit(1); });
"""
    with tempfile.TemporaryDirectory(prefix="ofb-scores-") as temp_dir:
        temp = Path(temp_dir)
        input_path = temp / "cases.json"
        harness_path = temp / "run.cjs"
        input_path.write_text(
            json.dumps(payload, separators=(",", ":")),
            encoding="utf-8",
        )
        harness_path.write_text(harness, encoding="utf-8")
        completed = subprocess.run(
            [node, str(harness_path), str(wasm.resolve()), str(input_path)],
            check=True,
            capture_output=True,
            text=True,
        )
    raw_results = json.loads(completed.stdout)
    results = []
    for (case_no, rows), raw in zip(test_cases.items(), raw_results, strict=True):
        got = np.asarray(raw, dtype=float).reshape(23, WIDTH)
        np.testing.assert_allclose(
            got,
            reference(rows),
            rtol=3e-12,
            atol=3e-10,
            equal_nan=True,
            err_msg=f"WASM/NumPy parity case {case_no}",
        )
        results.append(got)
    verify_acceptance(dict(zip(test_cases, results, strict=True)))
    return results


def main() -> None:
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--wasm", type=Path, help="WASM module built from scores.rs")
    source.add_argument(
        "--library",
        type=Path,
        help="native shared library built from scores.rs",
    )
    parser.add_argument(
        "--node",
        default="node",
        help="Node executable used for --wasm",
    )
    args = parser.parse_args()
    test_cases = cases()
    if args.wasm:
        wasm_results(args.wasm, test_cases, args.node)
        mode = "WASM/Node"
    else:
        native_results(args.library, test_cases)
        mode = "native"
    print(
        f"{mode} NumPy parity passed: {len(test_cases)} cases, counts 1/2/16/17, 23 metrics, acceptance edges passed",
    )


if __name__ == "__main__":
    main()
