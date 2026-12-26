# Portable Q1 parity · #239

The Q1 ZeroCrossing and EKF_Freq controls use the same C++ source for native and Wasm. They are not P03 parity claims. The educational phase demo is unchanged.

## Wire and procedure

The stream ABI version is 2. A caller owns 256 bytes of state, initializes it with the method ID and time origin, and pushes at most 65,536 f64 voltage samples per block. Output arrays contain f64 timestamps and Hz, uint8 validity and uint8 decision codes. The regular grid is 10 kHz and the origin here is −0.3 s. The Wasm exchange region is bounded inside fixed 4 MiB linear memory. Status 1 rejects dimensions, 2 rejects state and 3 rejects nonfinite or out-of-range input. Reset and split-block results must agree. The portable target is required, SIMD is optional on supported engines. The test rejects an incompatible module or a stale SHA-256.

Install TypeScript 5.9.3 on PATH. Build the modules with `python -m scripts.build_lab --docker -o artifacts/program/lab`. Use the native stream library built from native/ofb_kernels.cpp. Install Playwright and its matching Chromium and Firefox versions before running. No server executes candidate code.

```sh
python -m scripts.parity239 --native artifacts/program/stream.dll --manifest artifacts/program/lab/manifest.json --output artifacts/parity239 --playwright PATH_TO_PLAYWRIGHT
```

The harness writes identical little-endian f64 inputs, hashes and a report. It runs Python and native controls, then Node, Chromium and Firefox on portable and SIMD modules. Browser launches may use `PARITY_CHROMIUM_EXECUTABLE` and `PARITY_FIREFOX_EXECUTABLE` for compatible installed executables. The host must be little-endian. Use a new output directory. The fixed tolerances are 10⁻⁷ Hz for ZeroCrossing, 10⁻⁶ Hz for EKF_Freq and 10⁻¹⁵ s for timestamps. Masks and decision codes must match exactly between native and Wasm. Python supplies the frequency and validity comparison. The maximum 100-sample window RMSE is reported alongside the sample maximum. Deliberately shifted output, stale digests and corrupt bytes must fail.

## Tested configuration

On Windows, Node 25.4.0, Chromium 151.0.7922.34 and Firefox 151.0 passed both builds across steady, ramp, jump and sag inputs. The native/Wasm maximum sample and window errors were zero. The maximum Python/native difference was 8.53 × 10⁻¹⁴ Hz. The portable and SIMD modules were 10,386 and 10,490 bytes.

Median per-job initialization and input-copy times and warm throughput from the measured run are shown below. These are local observations, not guarantees. Initialization includes compilation and instantiation in a reused process, so browser caches may be warm. Copy timings below the browser clock resolution can appear as zero. Warm throughput uses ten resets and pushes of 8,001 samples. Peak RSS is the maximum sampled process-tree sum at 20 ms intervals across the run. Shared pages may be counted multiple times. Each Wasm instance has 4 MiB of linear memory.

| Runtime | Init ms | Copy ms | Samples/s | Peak tree RSS |
|---|---:|---:|---:|---:|
| Node | 0.512 | 0.052 | 27.1 M | 92 MiB |
| Chromium | 0.600 | 0.050 | 27.6 M | 368 MiB |
| Firefox | 1.000 | 0.000 | 5.3 M | 708 MiB |

The report retains per-case measurements, module and input digests, runtime versions and native timings. In addition to the reused-process measurements, `cold_process_probes` launches a new Node process for every runtime/case pair. Browser probes launch a fresh Playwright browser profile per process. The recorded process-startup time includes Node startup and, for browsers, browser launch, page setup, compilation, instantiation and the first push. OS and browser-binary caches are not flushed, so this is fresh-process startup rather than a guaranteed machine-cold disk-cache measurement. Peak RSS is the maximum sampled aggregate process-tree RSS at 20 ms intervals; short-lived peaks between samples may be missed and shared pages may be counted more than once. The report checks 16 distinct cases in each runtime (48 runtime/case results total), runs stale-digest and malformed-module controls in each engine, and checks invalid state, dimensions and nonfinite input in every valid module execution. Timings include instrumentation overhead and vary by machine. No independent accuracy or cross-platform equivalence claim follows from these fixtures.

## Fresh-process run evidence

The updated harness completed on Windows with Node 25.4.0, Chromium 151.0.7922.34 and Firefox 153.0, using the portable and SIMD modules (10,386 and 10,490 bytes). All 48 runtime/case rows passed; native/Wasm maximum sample error was 0 Hz and maximum Python/native difference was 8.53 × 10⁻¹⁴ Hz. Across the 16 fresh-process probes per runtime, median process-startup times were 132.712 ms for Node, 1,062.503 ms for Chromium and 2,554.502 ms for Firefox. Maximum sampled process-tree RSS was 51.1, 319.7 and 607.7 MiB respectively. These start times include browser launch and page setup and are not comparable to the in-process compile/instantiate times in the earlier table. The JSON report is written at `artifacts/060/cold-239f/report.json` for this run.
