# Native stream worker scaling · 233-v1

The benchmark compares the opt-in ABI 2 TKEO stream against the Python 252-v1 reference. It uses 16 deterministic 8,192-sample cases with frequency variation, a sag and alternating noise. Both paths must match decisions, validity, timestamps and frequency. Numeric tolerances are 1e-8 absolute and 1e-10 relative.

```sh
python -m scripts.stream233 --library artifacts/program/stream.dll --output artifacts/program/stream233
```

Build the strict native library first using the repository's native build instructions. Supply the matching shared library on other platforms. Use a new output root for fresh timing. Repeating the command resumes identity-bound case records and writes a separate resumed report. The identity includes library and source hashes, Python, NumPy, machine and configuration. Case results carry checksums. The report retains per-case deviations and preparation, computation and validation times.

Workers use spawn and one inner math thread. At most one job per worker is in flight. The process-tree RSS is sampled during execution and checked against the configurable `--memory-mib` ceiling (default 4096 MiB). Sampling can miss short peaks and is not an OS hard limit. Reference preparation precedes the timed groups. Wall time includes process startup, case preparation, execution, validation and result writes. Stage sums can overlap across workers.

## Observed run

Windows 11, Python 3.13.9, NumPy 2.5.5, Intel64 Family 6 Model 170, 22 logical CPUs. Library SHA-256 begins `cbe43f971383`. The full machine card and identity are in the generated report.

| Workers | Python wall s | Native wall s | Python compute sum s | Native compute sum s | Peak tree MiB |
|---:|---:|---:|---:|---:|---:|
| 1 | 1.185 | 0.827 | 0.363 | 0.025 | 86 |
| 2 | 1.122 | 0.883 | 0.429 | 0.053 | 126 |
| 4 | 0.904 | 0.861 | 0.479 | 0.079 | 208 |
| 8 | 0.983 | 0.997 | 0.600 | 0.202 | 370 |

All cases matched with zero observed maximum Hz and time deviation. The native kernel reduced compute time. Process startup and preparation dominate these short jobs. Eight workers provide no end-to-end gain over one native worker in this run. Keep native execution opt-in and measure representative larger workloads before adopting it. These single-run timings do not establish a general speedup.

## P03 acceleration in 0.6.0

[Open the paired study](https://jlmayorgaco.github.io/py-power-systems-frequency-estimator-open-bench/laboratory/studies.html) and select **Use accelerated kernels** to try the optional route. Select one condition and one block before a larger campaign. The laboratory requires a browser with WebAssembly SIMD for this option. An unavailable or invalid module interrupts the run. Uncheck the option to return to the reference engine. Its checkpoints remain separate. Accelerated runs can be exported locally. Only the reference route prepares public drafts.

### What changed

The existing ABI 1 kernels and ABI 2 TKEO stream are unchanged. The separate P03 block library exports `ofb_panel233_version()` and `ofb_panel233_run()` with the bounds in [panel233.hpp](../../native/panel233.hpp). It processes IpDFT and TFT for the frozen 60 Hz, 10 kHz, 333-tap configuration. Each call starts a new record with a length between 0 and 8,001. Voltage, coefficients and returned Hz use non-overlapping float64 buffers. Input index, represented time and availability follow the original `estimate(t, v)` clock. A held estimate does not certify a new measurement. Use the existing stream ABI for partitioned stateful operations.

Each batch accumulates four independent outputs in parallel. Each output retains the original left-to-right tap order. The kernel checks lengths, finite input and coefficients before writing a result. IpDFT starts at 60 Hz and holds rejected updates. TFT includes its zero-padded startup and retains extreme finite estimates. The reference constructors supply the coefficients once per worker. Strict floating point, disabled contraction and the original solver policies apply.

For Prony, ESPRIT and Koopman the browser slices windows at the original absolute update indices and calls the original P03 decomposition functions. Each worker stores at most eight prefixes per method. A hit requires 3,000 identical timestamp and voltage samples, matching geometry, settings and stride. The next window takes its history from the current record. Grouping jobs by block increases the chance of a match. This does not change SVD, least-squares or root selection. See [the numerical limits of earlier alternatives](PRONY275.md).

### Paired kernel measurements

The [machine card and measurements](evidencia/panel233/filters.json) cover 40 primary cases × 60 blocks per method on Windows 11, Intel Core Ultra 9 185H. The experiment used the pinned P03 defaults, 8,001 samples per record, warmed calls and one math thread. Both browsers used the same desktop-generated input and coefficient bytes. A test harness compared all 38,404,800 output samples per backend against the original traces before reducing errors. The fixed criterion is |error| ≤ 10⁻⁸ Hz + 10⁻¹⁰ × |reference| with identical validity and failure decisions.

| Execution path | IpDFT s | TFT s | Total s | Maximum absolute error in Hz |
| --- | ---: | ---: | ---: | ---: |
| Python with Numba | 32.044 | 26.223 | 58.267 | 0 |
| Native C++ | 6.906 | 4.384 | 11.290 | 0 |
| Chromium portable Wasm | 20.600 | 11.751 | 32.351 | 1.43 × 10⁻¹⁴ or less |
| Chromium SIMD | 10.464 | 5.842 | 16.306 | 1.43 × 10⁻¹⁴ or less |
| Firefox portable Wasm | 169.796 | 109.228 | 279.024 | 1.43 × 10⁻¹⁴ or less |
| Firefox SIMD | 106.565 | 66.957 | 173.522 | 1.43 × 10⁻¹⁴ or less |

The table sums call durations and includes host-buffer transfers in the native and Wasm calls. It excludes compilation, preparation, file transfer, scoring and validation. The native and Python calls alternate order. The two Wasm builds also alternate within a browser. The engines ran at different times with other CPU jobs active. Interpret the differences as observations on this machine. The two filters represented less than 0.5% of the earlier grouped desktop worker time. Their speedup cannot predict total campaign time.

A [separate Chromium probe](evidencia/panel233/browser.json) compared the raw 16 × 8,001 predictions for F01, F02 and F34 at block 0 using the browser's own generator and coefficients. All masks and failure outcomes matched. The largest sample difference was 1.43 × 10⁻¹⁴ Hz or less. F02 and F34 reused the first prefix. The three single observations include both Python and Wasm and do not establish precision for an entire in-browser campaign.

### Reproduction

Use a trusted build environment with the numerical versions recorded in the machine card and the [verified #232 campaign](REVISION-PERFIL-05.md). The Git checkout of P03 must contain commit `1f0a249989574fd7be402192597ed5a9b46ab220`. Use new directories to time fresh runs and keep records from different backends separate. The commands below use Bash and the pinned Emscripten container. The recorded digest requires the matching Windows runtime, BLAS builds, Python packages and reference adapter. On Linux first generate and independently verify a same-platform baseline with the #232 workflow. Set BASE and OFB_VERIFIED_PIN to its location and trusted digest. The replay rejects mismatched runtimes. On Windows the measured native build used Zig 0.14.1 with `zig c++ -shared -O3 -ffp-contract=off -fno-fast-math -std=c++17 -DNDEBUG native/panel233.cpp -o panel233.dll`.

~~~sh
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export PYTHONPATH=src
OUT=artifacts/233
PAPER=../paper-P03-sgsma-frequency-estimators-benchmark
BASE=${BASE:-artifacts/profile232-production-full/campaign}
case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*)
    PIN=9b89856538a282ca190115a915c001d53599fd276ee9befe3f0a1bf2dff3bb92
    LIB=build/native/panel233.dll
    python scripts/build_native.py --panel233 --compiler zig ;;
  Linux*)
    PIN=${OFB_VERIFIED_PIN:?Provide the independently verified Linux digest}
    LIB=build/native/panel233.so
    python scripts/build_native.py --panel233 --compiler g++ ;;
  *) exit 1 ;;
esac
python -m scripts.build233 --docker -o "$OUT"
python -m scripts.bench_panel233 --paper-repo "$PAPER" --baseline "$BASE" --expected-sha256 "$PIN" --library "$LIB" --output "$OUT/filters"
node scripts/bench_panel233.cjs "$OUT/filters" "$OUT" chromium
node scripts/bench_panel233.cjs "$OUT/filters" "$OUT" firefox
python -m scripts.prony_prefix275 --paper-repo "$PAPER" --baseline "$BASE" --expected-sha256 "$PIN" --workers 12 --full --output "$OUT/fresh"
python -m scripts.prony_prefix275 --paper-repo "$PAPER" --baseline "$BASE" --expected-sha256 "$PIN" --workers 12 --full --panel-library "$LIB" --output "$OUT/hybrid"
python -m scripts.report233 --reference "$OUT/fresh" --hybrid "$OUT/hybrid" --filters "$OUT/filters" --output "$OUT/comparison"
~~~

The summary additionally rejects filter runs whose largest absolute error exceeds 10⁻⁸ Hz, a stricter aggregate screen than the mixed tolerance used for individual samples. For the original #275 files the reducer checks worker and Prony timing sums and assignments. New runs also bind the timing CSV by SHA-256. The paired report verifies the complete primary inventory, input bytes, status, timestamps, masks and predictions. It compares onset, post-event and late RMSE by method and block. The two CPU wall times include all 2,700 records. The 300 supplemental controls are excluded from primary results. The browser kernel harness runs the two compiled methods on all 2,400 primary records. It does not rerun the other fourteen inside each browser.

Use [the lab build instructions](LAB240.md) and Playwright to inspect the actual Pyodide bridge. Point the test-only raw capture at a local laboratory base URL, including its trailing slash.

~~~sh
node scripts/check_panel233.cjs http://127.0.0.1:8911/ artifacts/233/browser.json
OFB_PANEL_RUN=1 python -m pytest tests/test_panel233_native.py tests/test_hot233.py tests/test_panel233_pinned.py tests/test_report233.py
~~~
