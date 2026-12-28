# Method studio · laboratory roadmap #362

Open **Method studio** from the [browser laboratory](https://jlmayorgaco.github.io/py-power-systems-frequency-estimator-open-bench/laboratory/studies.html#studio) on a deployment that includes this build. The tab runs on the researcher's machine. No sign-in, Docker installation, backend compiler or automatic upload is required.

## First experiment

1. Start with F34, one block and one worker. The event occurs at sample 3,000 of 8,001. The method receives elapsed seconds at 10 kHz and per-unit voltage. The plots show time relative to the event. Return Hz or NaN.
2. Edit the interpolated zero-crossing example. Choose **Prepare method** and verify that 17 methods appear. Changes invalidate the prepared candidate. Use **Save source** before leaving the page. The code lives in the current tab.
3. Run the study. Inspect the voltage, estimates, failures, common coverage and RMSE in mHz. Compare the same window and set of methods. **Use controls only** detaches the draft. **Compare your own Wasm estimator** accepts [ABI v1](SDK242.md) files.
4. Once the service worker has cached the assets, reopen the same origin and prepare identical code to resume. Each language and optional accelerator needs its own first online run. Browser storage can be evicted. A new build can invalidate old checkpoints. Export permanent copies.
5. **Export JSON** saves local diagnostic data. **Save review file** is available after a complete study with a prepared method. It includes the plan, hashes, coverage, errors and failures. It omits code, traces, local filenames and binaries. Sharing is a separate decision.

| Path | Browser execution | Limits |
| --- | --- | --- |
| Python | CPython 3.12 in a disposable WASI worker. About 25 MiB before compression. | Limited standard library. No package installer or JS bridge. Guest linear memory is capped at 256 MiB, excluding the host and controls. The code check allows 30 seconds and each Python block allows 40 seconds. Printed output is discarded. |
| C++17 | Local Clang and LLD in a worker. About 71 MiB before compression. | Freestanding single file. No headers, exceptions or RTTI. Use the supplied exports and fixed 128 KiB memory. |
| Rust | View the source and run the precompiled example or load your own ABI v1 file. | Source compilation in the browser remains open. The optional [workstation](STUDIO360.md) can compile Rust source. |
| Control panel | Studio runs P03 ZCD in Rust. The other reference implementations run in Pyodide. Optional C++/Wasm kernels cover IpDFT, TFT, Prony, ESPRIT and Koopman. | Each worker needs its own interpreter. Start small. A 40 × 60 run evaluates 38,400 controls plus 2,400 candidate blocks. |

Only run source you trust. Python's wrapper calls the method one sample at a time, but an author can inspect the buffered voltage record. The worker receives no reference signal or scenario ID. Neither a local run nor a hash proves causality, provenance or compliance with an instrument standard.

## Scientific contract

The experimental `studio-web-v1` path generates voltage and regular frequency in Rust/Wasm. A build freezes the original 60 paired PCG64 phase and noise draws from seed 2091217. All methods in a record share the same signal. Tiny floating-point differences can change its SHA-256 digest. Historical `panel-web-v1`, the diagnostic catalog and Quick comparison retain separate identities. Registry checkpoints depend on the bytes of any selected private weights or replay file.

Rust computes 23 fields, including coverage, common support, RMSE, bias, peak error and acquisition. The event sample is excluded from post-event scoring. The first 200, full 5,000 and last 2,000 post-event samples define the review windows. At least 95% of each window must be finite across all methods and the reference. A sparse method can change all scores. A fixed comparison of the two Quick controls helps distinguish this effect. Quick's delay masks startup. Its original 120 seeds cover initial phases from 229.0° to 245.6° only.

The Rust queue reserves blocks in condition order and counts completed indices once. Browser code manages CodeMirror, workers, plot rendering and IndexedDB. A cancellation terminates workers and preserves completed checkpoints. JavaScript also supplies elementary math imports to the Rust simulator. A fully native Rust port of all controls remains a separate validation task.

## Reproduce a static build

Maintainers need Node, npm, Python with NumPy and Docker for the pinned build toolchains. Browser users only need the generated site over HTTPS or loopback. Use a fresh output directory. The two site builds use distinct manifests.

```sh
python -m scripts.studio --browser --directory build/preview/laboratory
python -m scripts.check_lab_site build/preview/laboratory
python scripts/check_studio_signals.py build/preview/laboratory/studio.*.wasm
python scripts/check_studio_zcd.py build/preview/laboratory/studio.*.wasm
python scripts/check_studio_scores.py --wasm build/preview/laboratory/studio.*.wasm
python -m scripts.serve_lab build/preview/laboratory --port 8921
```

In a second terminal with Playwright and Chromium installed, run the following checks against your own local build. On shells that do not expand wildcards, pass the exact module filename from the build.

```sh
node scripts/check_browser_studio.cjs http://127.0.0.1:8921/ build/studio-qa
python -m scripts.review_studio build/studio-qa/review.json --site build/preview/laboratory
```

Compare a second controlled run with `--rerun path/to/second.json`. The reader never runs submitted code. Its output stays `unverified`. A different researcher must reproduce results before promotion. A signal parity check covers all 19,202,400 samples in each channel. It does not rerun the full estimator matrix.

## Delivery and review

| Issues | Work | Evidence required |
| --- | --- | --- |
| [#366](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/366) | Audit simulator clocks, phase range, masks and local assets | Negative tests and visible comparison limits |
| [#363](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/363) and [#364](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/364) | Rust waveform generation and scoring | All 2,400 traces and 23 fields against independent checks, including missing outputs |
| [#365](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/365) and [#367](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/367) | Python guest and static delivery | Clean browser, offline restoration, same-origin traffic and verified deployment |
| [#368](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/368) | Local source compilers | Valid, invalid and custom methods, resource measurements, cancellation and license tracking |
| [#369](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/369) | Queue and control ports | Per-method trace, clock and mask parity, matched timings and full campaign |
| [#370](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/370) | Registry and independent evidence | Distinct study, diagnostic and standards profiles. Independent reruns and low-resource testing |

The [tracking issue](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/362) records outstanding work. The original workstation build is still available. Browser Studio has no endpoint for submitting source.

## Third-party components

The lockfile pins CodeMirror, CPython WASI, browser_wasi_shim and YoWASP Clang. The generated `wasm-licenses.*.txt` contains the upstream notices. CodeMirror's license is included in the application script. The WASI interpreter has a modified memory declaration. Clang's loader uses content-addressed URLs and omits the unused sysroot. The YoWASP package README and [repository license](https://github.com/YoWASP/clang/blob/develop/LICENSE.txt) state Apache-2.0, while the npm metadata for the pinned version states ISC. Both origins are recorded for review. LLVM uses its Apache-2.0 license with LLVM exceptions.
