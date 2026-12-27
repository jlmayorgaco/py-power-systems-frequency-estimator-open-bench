# P03 subspace acceleration

For full C++ and WebAssembly estimation see [the portable implementation](SUBSPACE337.md).

[Experiment #244](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/244) · [Measurement plan](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/244#issuecomment-8106545203) · [Grouped replay](PRONY275.md) · [CPU control](NATIVO233.md)

The experimental `--subspace` switch changes only the frozen Prony, ESPRIT and Koopman predictions in a grouped #233 replay. It leaves the CLI, browser defaults, paper sources and reference archives alone. Every full candidate run must pass the per-sample checks before producing a summary. Keep this switch opt-in. An acceptable result on the fixed P03 inputs does not qualify other signals or machines.

## Numerical decisions

| Method | Matrix and clock at 10 kHz | Accelerated operation | Return to P03 |
| --- | --- | --- | --- |
| Prony | 166 × 168 Hankel, 333 samples, indices 339, 349, … | Select five largest eigenpairs of the symmetric Gram matrix with LAPACK DSYEVR. Use four left modes and the shifted least-squares fit. | Insufficient excitation, uncertain rank or separation, competing low-frequency poles, boundary proximity or disagreement with the leading pair. |
| ESPRIT | 83 × 85 Hankel, 167 samples, indices 169, 179, … | Rank-two iteration with a trace separation test and residual gate, then a two-dimensional shift fit. | Weak excitation, failed shifted Cholesky, low separation, unresolved residual, ill-conditioned fit or a frequency near or outside the valid range. |
| Koopman | 125 × 125 shifted pair, 250 samples, indices 0, 10, … | Retain zero padding and deterministic dither. Use the same rank-two iteration and a projected generalized eigenproblem. | Padded startup, weak excitation, uncertain separation, unresolved residual or ambiguous physical frequency. |

### Rank-two calculation

Write X for the data matrix and Y for its shift. For an orthonormal Q with two columns, compute B = XᵀQ, Z = XB and A = QᵀZ. Reorthogonalize Z for the next iteration. The energy outside Q is τ = ‖X‖²_F − tr(A). In exact arithmetic the third eigenvalue of XXᵀ is at most τ. We require a positive margin g = λmin(A) − max(τ, 0) greater than 10⁻⁸ ‖X‖²_F. Accept a basis only when ‖Z − QA‖_F ≤ 5 × 10⁻¹⁴ g within 16 iterations. Otherwise call the original core. This is a subspace diagnostic. The end-to-end frequency check is separate.

In the accepted basis the Koopman operator is (QᵀY) B A⁻¹. Changing the basis within the leading subspace preserves its eigenvalues. ESPRIT uses consecutive rows of Q in its shift equation. The code evaluates the trace and determinant of each two-by-two problem, avoiding an explicit matrix inverse. If a stable complex conjugate pair cannot be identified the original implementation decides the result. ESPRIT also checks the trailing spectrum because a well-separated leading pair does not exclude nonconvergence of the original full SVD.

### Precision and failure checks

- All signal and solver data are binary64. CPU matrix products use the installed BLAS dispatch with one inner thread. The scheduler uses independent processes, clearing its prefix cache between blocks. A separate thread test assigns a new estimator and its own observations to each job.
- Prony clears invalid estimates. ESPRIT and Koopman preserve their original update thresholds and hold behavior. A rejected update runs the original solver on the current window. No truth, archived frequency or future observation enters the decision.
- Squaring the condition number in a Gram solve can amplify error in small modes. A pilot with a competing pole exceeded the tolerance on F19. A 200 Hz tone plus a weak 60 Hz tone also exposed an unsafe single-pole decision. The revised guard rejects both ambiguity and disagreement with the strong pair. These are development regressions, not an independent validation set.
- The gate requires equal input bytes, time grid, reference, failure codes and finite masks. Every finite estimate must satisfy |Δf| ≤ 10⁻⁸ Hz + 10⁻¹⁰ |f_P03|. The previous exact Prony comparison for scheduling alone remains separate. The solver changes arithmetic and is not claimed to be bitwise identical.
- Primary metrics cover 40 conditions × 60 blocks × 16 methods. The five extra conditions stay separate. The two known ESPRIT exceptions have to originate in the original solver at N03-14 index 7359 and N03-47 index 5839. A different failure, even one with the same Python exception type, invalidates the replay.
- Diagnostics count actual solves and fallbacks. Reused prefix outputs, skipped updates and held reporting samples are not new solves. The reducer authenticates the timing tables, update logs and final trace inventories against the recorded digests. It rejects changes in any of the other 13 methods.

## Reproduce on a trusted checkout

Follow the [#233 environment instructions](NATIVO233.md) for the pinned P03 repository, the externally verified #232 baseline and a locally built panel library. Set PAPER, BASE, PIN and LIB accordingly. The historical Windows digest requires the matching Python, BLAS, operating system and adapter. For other platforms, independently regenerate the baseline and verify failure behavior before interpreting any comparison. Use fresh output directories.

~~~sh
export PYTHONPATH=src
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMBA_NUM_THREADS=1
OUT=artifacts/244
python -m scripts.prony_prefix275 --paper-repo "$PAPER" --baseline "$BASE" --expected-sha256 "$PIN" --workers 12 --full --panel-library "$LIB" --output "$OUT/reference"
python -m scripts.prony_prefix275 --paper-repo "$PAPER" --baseline "$BASE" --expected-sha256 "$PIN" --workers 12 --full --panel-library "$LIB" --subspace --output "$OUT/optimized"
python -m scripts.report244 --reference "$OUT/reference" --optimized "$OUT/optimized" --output "$OUT/comparison"
python -m scripts.subspace_pairs244 --paper-repo "$PAPER" --power "$POWER" --output "$OUT/warm"
~~~

The full wall clocks include compilation, startup, 2,400 primary records, 300 controls and verification. The pool clocks exclude the initial inventory and final validation. The method columns sum overlapping worker durations only for primary cases. The separate warm test alternates six pairs on F34-00 without prefix sharing. Its thread trial repeats the same twelve method/record jobs on one, two and four threads. Pool creation and collection are included. Neither trial is a new Monte Carlo draw.

## Projection qualification

The device experiment measures X = HᵀQ and Y = HX for the ESPRIT geometry. H uses synthetic F34-00, length 167, inclusive endpoints 3169 + 10i. The fixed random probe Q uses seed 244. Each backend consumes the same two-column data. X feeds the second multiplication. This test excludes the iterative solver, fallback policy, pole selection and frequency reporting.

Set POWER to the observed power plan. Use Zig 0.14.1, Docker with the Emscripten image pinned by the laboratory, Node with Playwright and a local Chromium installation. The GPU command needs a Python environment with PyOpenCL and an FP64 device. It records an unsupported result when no such runtime exists.

~~~sh
python -m scripts.projection244 --compiler "$ZIG" --power "$POWER" --output "$OUT/idle-projections"
python -m scripts.gpu_subspace244 --power "$POWER" --output "$OUT/idle-gpu"
python -m pytest tests/test_subspace244.py tests/test_report244.py tests/test_projection244.py tests/test_gpu_subspace244.py
~~~

Scalar C++ disables auto-vectorization and FP contraction. AVX2 uses two rows and two columns with scalar odd-row handling and is skipped without a compatible CPU. Native timings use preallocated buffers with a reusable thread pool. The three Wasm builds use independent binaries. The local server binds to loopback, sends isolation headers and checks that only the pthread build uses shared memory. Browser timings include copies and dispatch. The native and Wasm projections must reproduce the ordered scalar results. The preallocated GPU trial includes transfers of input segments and Q, both kernels, both result copies and queue synchronization. It compares both arrays against NumPy on preassembled matrices with absolute and relative tolerance 2 × 10⁻¹³. Compilation and buffer allocation are recorded separately. The GPU projection error is dimensionless and is never treated as an error in Hz.
