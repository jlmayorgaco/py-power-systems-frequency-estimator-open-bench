# CPU acceleration evaluation

## Protocol fixed before the run

Use the bundled paired study at 10 kHz, 1.6 s, master seed 42 and eight seeds. Run the registered Python scalar path with one worker, C++ with one worker and C++ with four workers. Run once for warm-up, then rotate the starting order through six repetitions. Include the original report, evidence serialization and scoring in the end-to-end wall clock. Verify each persisted trial outside that timer. Match the sample grid, signal digest, valid masks, seed, statuses and counts exactly. Bound trace and window error at 1e-8 Hz absolute with zero relative tolerance. Stop on any disagreement. Record the median and range, process RSS high-water mark when available and cold preparation costs.

Require a median end-to-end speedup of at least 2.0 and peak process RSS below 1024 MiB before considering a default change. A missing memory measurement is inconclusive. Loading an existing DLL does not measure compilation. The earlier [native experiment](MOTOR.md) recorded separate cold and warm compilation costs. The scalar and native methods contain no device transfer. Host-side validation and marshaling remain part of the measured path.

The other intended workloads are an external CSV exchange with two controls and one candidate, then a P03 acquisition-scale run with 17 methods and 30 shared seeds. Only compare variants that provide the same methods and references. A library supporting two methods cannot be extrapolated to the full P03 workload. Stop at the first unsupported combination and retain the existing backend policy. No claim for Rust, JIT, GPU or browser performance follows from CPU measurements.

Use `python scripts/evaluate_acceleration.py --library build/native/ofb_kernels.dll --output build/acceleration.json` after building the library. The output records per-run seconds and the observed process memory peak. Timing the verified reports includes the cost of producing manuscript-independent plots. Separate repetitions of selected traces can use `profiling.phases.profile_repetitions`. Do not use that recipe to count additional scientific trials.

## Local observations on 2026-12-15

[Raw observations](acceleration_windows.json) contain the cold pass, all six repetitions per arm and 14 pairwise checks. Windows 11 x64, Intel Core Ultra 9 185H, Python 3.13.9 and NumPy 2.5.5. Existing library SHA-256 starts with 920de79efc07. No new compilation was included. The workstation was shared with other test work. Ranges describe the observed repetitions and are not confidence intervals.

| Arm | Setup (s) | Simulation and scoring (s) | Persistence (s) | Report (s) | Total median (s) | Total range (s) | Process high water (MiB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Python scalar | 0.00176 | 3.51397 | 0.13554 | 0.75683 | 4.42382 | 4.294–4.857 | 233.84 |
| C++ one worker | 0.00203 | 0.00958 | 0.15082 | 0.78926 | 0.95908 | 0.877–1.072 | 237.27 |
| C++ four workers | 0.00223 | 0.00637 | 0.14875 | 0.79126 | 0.94359 | 0.887–1.031 | 257.09 |

The high water mark is cumulative across all arms in one process. The component medians do not sum to the median of the total. This experiment materializes each eight-trial batch before writing to separate the timers. It groups signal generation, the estimator and metrics together, so it cannot attribute the speedup to an individual kernel. The validation step reloads the saved traces after timing. The largest frequency disagreement was 8.53e-14 Hz, the largest score disagreement 2.85e-14 Hz and all masks agreed.

C++ is 4.61 times faster with one worker and 4.69 times faster with four for this task, including report generation. Four-worker and one-worker ranges overlap. Keep the optional native adapter for these two supported methods and the current portable default when no library is supplied. Do not increase workers automatically. Using the earlier cold compile estimate of 17.881 seconds and the observed 3.46 seconds saved per batch, break-even is about six eight-trial batches. A warm compilation or prebuilt library changes that estimate.

The external estimator exchange and 17-method acquisition cannot be measured end to end with this native adapter. Those comparisons remain unmeasured. The data support no change to the global architecture or to external method rankings.
