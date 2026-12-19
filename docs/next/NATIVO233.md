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
