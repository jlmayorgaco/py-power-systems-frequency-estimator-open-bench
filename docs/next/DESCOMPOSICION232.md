# Decomposition workload supplement · #232

The [main profile](PERFIL232.md) measured 60 F34 blocks with TKEO. This supplement adds the P03 Koopman (RK-DPMU) decomposition method on the same 60 F34 inputs. The earlier first-call table identified Koopman as the least expensive of the three sliding decompositions in that observation. This choice does not establish a general ranking of decomposition algorithms.

Run from the repository root with the pinned P03 checkout and the existing verified #209 campaign. Use a new output directory.

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
$py = '.\build\v224\Scripts\python.exe'
& $py -B scripts/profile232_extra.py --paper-repo ../paper-P03-sgsma-frequency-estimators-benchmark --evidence artifacts/209/run --output artifacts/program/extra232 --workers 6
```

The input is 8,001 float64 voltage samples and timestamps per block, 10 kHz, with the event at sample 3,000. Each checkpoint is checksum-verified and its reconstructed input and reference are checked by the existing reader. The output records the input SHA-256, prefix time, five continuation times, error and status. Each worker initializes the pinned P03 source from its Git object. The prefix consumes the first 3,000 samples using the original estimator. Each continuation deep-copies that state and processes the remaining 5,001 samples through the original vectorized method. One untimed continuation warms the path and verifies shape, finite mask and values against the saved campaign. Five repeats follow per block. The repeated outputs must match the warm result exactly. The comparison with the saved trace uses absolute tolerance 10⁻⁸ Hz and relative tolerance 10⁻¹⁰.

## Observed run

Windows 11, Intel64 Family 6 Model 170, 22 logical CPUs, Python 3.13.9, NumPy 2.5.5, SciPy 1.18.1, Numba 0.68.1, llvmlite 0.50.0, threadpoolctl 3.8.0. Six workers, one native math thread per worker. The P03 revision is `1f0a249989574fd7be402192597ed5a9b46ab220`.

| Stage | Observed time |
|---|---:|
| Source extraction and verification | 3.01 s |
| Pool wall time, including startup and JIT | 111.83 s |
| Verified input reads, summed across blocks | 1.88 s |
| Prefix initialization and processing, summed | 93.22 s |
| Warm continuation, summed per repetition | 89.03–95.13 s |
| Median summed warm continuation | 92.78 s |

Per-block continuation median was 1.512 s, range 1.162–2.211 s. Prefix and continuation dominate the measured work. The sampled process-tree peak RSS was 1,062,658,048 bytes. Shared pages may be counted more than once and 100 ms sampling can miss peaks. The pool completed 60 blocks in 111.83 s with five measured continuations each. All 60 passed, with zero maximum difference from the saved predictions. The observed 0.537 blocks/s includes all five continuations, warm-up, startup and verification.

The output directory contains `summary.json`, `blocks.json` and `timings.csv`. The original run predates the added machine-card fields in the script. Prefix timing includes first-use compilation where encountered. The summed times are worker elapsed times and can overlap. They cannot be added to the pool wall time. Repeats are consecutive within a block, so they do not remove time-of-run load effects.

## Remaining gates

This supplement measures one method and one condition. It does not reproduce a full cold campaign, isolate every solver call inside Koopman, or establish a speedup for the other methods. A complete cold campaign still needs separately timed compilation, solver calls and persistence under comparable load. The main profile contains report replay stages and preserves its historical failures. A new acceleration proposal needs repeated paired measurements on the same inputs and must preserve masks and values.
