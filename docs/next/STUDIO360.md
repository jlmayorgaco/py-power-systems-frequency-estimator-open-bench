# Local method editor · #360

A researcher supplies a causal frequency estimator. The paired study owns sampling, simulated voltage, references, control implementations, common support, scoring and exports. A review file contains data only. Nothing is submitted automatically.

For a browser-only workflow, start with [Method studio](BROWSER362.md). This document covers the optional workstation compiler, including custom Rust source.

## Run on one workstation

From a trusted checkout with Python 3.10+, Node.js with npm and Docker running Linux containers, run the following command.

```sh
python -m scripts.studio
```

The first build downloads locked JavaScript dependencies, compiler images, the Rust target and the pinned NumPy wheel. It installs dependencies with `npm ci` in `web/panel` and `lab/studio`. Later sessions reuse the generated site and local images. To rebuild after an update choose a fresh directory with `--directory artifacts/studio-next`. Stop the process with Ctrl+C.

1. Open [Paired study on this device](http://127.0.0.1:8920/studies.html) in a modern Chromium browser. Start with F34, one block and one worker. Select accelerated kernels separately if wanted.
2. Choose Rust, C++ or Python. The examples estimate the interval between interpolated rising zero crossings. Change the algorithm, keeping its state reset and step interface. The first timestamp is 0 s. Return Hz or NaN. Each record has 8,001 samples at 10 kHz.
3. Select **Prepare method** and check that method 17 appears. Preparation compiles Rust or C++ and loads Python and checks its required entry points. The worker checks the interface at execution. **Run study** evaluates the 16 controls and the candidate. **Use controls only** detaches the candidate. An edited draft cannot silently run a previous binary.
4. Save source locally before closing the tab. After a restart, prepare the same source again to recover compatible checkpoints. Jobs use one, two or four local workers. Repeated blocks consume time, not server credits. Keep the tab open. If browser storage is unavailable, progress lives in memory.
5. **Export JSON** includes the local diagnostic series. **Save review file** is available for complete method studies, including studies with disclosed failures. It exports only the plan, identities, shared sample counts and 17 RMSE values in mHz for each onset, post and late window. It omits source, binary, filenames, traces, user identity and system paths. Check the contents before sharing. The public issue form stays disabled for Studio runs.

The full plan has 40 conditions × 60 blocks. That gives 38,400 control evaluations and 2,400 candidate evaluations. The editor does not automatically launch the full matrix. Scaling workers changes scheduling only. A slow machine can resume on the same browser origin. Storage eviction and moving a run to another device remain limitations.

## Implementation and trust boundaries

| Responsibility | Current implementation | Boundary |
| --- | --- | --- |
| Editor and scheduling | Rust/Wasm exports the template, sample clock, result checks and permitted plan dimensions. CodeMirror and the existing browser controller handle editing, DOM, workers and IndexedDB. | Pages uses separate static workers. This workstation compiler endpoint is restricted to loopback. |
| Local preparation | A loopback Python helper accepts same-origin requests on 127.0.0.1. Only fixed compiler commands run in disposable Docker containers. | No candidate compiler receives host mounts, network access, Docker socket, or publication credentials. Compilers read the source on stdin. |
| Rust and C++ | Rust 1.87, edition 2021, no_std, or freestanding C++17. Fixed memory, no imports, single source file, 64 KiB module limit. | Each block runs the [Wasm v1 interface](SDK242.md) in a disposable worker. Guest code receives the current voltage and elapsed seconds. |
| Python | CPython in the pinned local tool image, standard library only. One fresh container per block. | This path has startup overhead. It supplies samples to reset/step code. It does not prove causality or prevent a determined author from inspecting the interpreter. |
| Reference | The existing Pyodide and NumPy study with optional C++/Wasm acceleration. The frozen 16 controls share exactly the same voltage as the candidate. | A candidate can change common support. Compare scores only within the same complete plan and mask. |
| Review | A data-only reader checks the trusted site manifest and the paired result grid. | A digest identifies bytes. Independent reruns and reviewer decisions remain separate. |

Run only source you trust. The helper is for a single researcher on their workstation. Do not proxy it or expose it on a LAN. Docker limits computation to one CPU, 512 MiB, a read-only root, a small temporary filesystem, no network, a non-root user and bounded execution per job. Up to four jobs can run concurrently. A cancelled browser job can leave its current local process running until timeout. Compilation errors can display source locally. Never run an executable supplied as review evidence.

## Check a receipt without executing code

Use your own trusted build of the corresponding revision and assets. Do not trust a site manifest sent with a submission.

```sh
python -m scripts.review_studio review.json --site artifacts/method-studio
python -m scripts.review_studio review.json --site artifacts/method-studio --rerun second.json
```

The reader checks the schema, build pins, candidate digest format, ordered methods, expected blocks, input digest format, failures and shared counts. Shared coverage below 95% withholds the score. Onset contains 200 samples, late contains 2,000 and post contains 5,000. The counts in the two disjoint subwindows must fit inside post. Duplicate keys and unknown fields are rejected. The second command compares parsed data exactly. A mismatch calls for inspection of the full exports. A copied file can also match.

Status stays `unverified`. This summary cannot independently recover waveforms, prove causality, reproduce a mask from raw outputs or establish that reported scores are true. [Reviewer acceptance](REVISION243.md) requires separate evidence. An uploaded file must never become a leaderboard entry merely by passing schema checks.

## Data and migration plan

1. **Keep identities stable.** The [paired generator](../../src/openfreqbench/application/panel_signals.py) and [scorer](../../src/openfreqbench/metrics/panel.py) determine F01–F40 and the window definitions. The [registry snapshot](protocols/catalog238.json) supplies 40 methods and 28 scenarios to the separate catalog. These are different experiment families. Unsupported channels and records without truth must stay visible. The editor currently targets the paired panel.
2. **Port by contract.** Move the run planner, waveform generator, reference, masks and metrics into a shared Rust crate with native and Wasm targets. Keep validated C++ kernels behind their ABI while qualifying each replacement. Require the published protocol, unchanged seeds and clocks, agreed numerical tolerance, equal mask and failure behavior, plus the sparse controls in #351. Compare full 16 × 40 × 60 runs under matched load before changing the default.
3. **Expose eligible measurement profiles.** The editor identifies the repository's [IEC/IEEE screening code](../../src/openfreqbench/metrics/iec_2018.py). It cannot turn a P03 condition into a PMU test. Add a distinct study with class, nominal frequency, reporting clock, time alignment, units, exclusions and reference provenance. Keep [pending criteria](profiles/pmu.md) disabled. No device certification follows from this workflow.
4. **Connect a read-only catalog.** Publish immutable snapshots of approved protocols, scenario descriptors, method releases and evidence IDs. Resolve by version and digest. The browser may cache the snapshot. Keep reviewer and database credentials off clients. No central database endpoint or write credentials are configured in this checkout.
5. **Offer an opt-in review queue.** Accept the data-only receipt after explicit consent. Reject duplicates and incompatible protocol revisions. Retain separate states for reported, independently rescored and independently reproduced results, with withdrawal history. Require an independently generated reference and marker of output freshness before ranking. Keep computation and third-party code off the service.
6. **Reduce installation cost.** Ship a reviewed local launcher with prebuilt toolchains and incremental storage. Keep the hosted browser path for Wasm files. Evaluate a browser-only Python environment separately for isolation, dependencies, memory and startup costs.

## Regression checks

```sh
python -m pytest tests/test_studio360.py tests/test_studies338.py
cargo test --manifest-path lab/studio/Cargo.toml
python -m scripts.check_lab_site artifacts/method-studio
node scripts/check_studio.cjs http://127.0.0.1:8920/ artifacts/studio-qa
```

The browser check needs Playwright with Chromium, the running local studio, and the configured local images. It exercises F34 in three languages, export, reattachment, edit invalidation, the full plan count, an intentional compile error, private network traffic and mobile layout. A smoke test is not a new scientific campaign.
