# Portable P03 estimators

The optional engine implements complete sliding Prony, Koopman and ESPRIT in
double-precision C++17. The same translation unit compiles to a native library
and a standalone SIMD WebAssembly module. The default path remains available.
The [previous acceleration study](SUBSPACE244.md) gives the frozen P03 profile
and its historical baseline. The changes are tracked in
[#337](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/337),
[#338](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/338)
and [#339](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/339).

## Run a study locally

In the browser laboratory, open the paired study and enable **Use accelerated
kernels** before starting. The distributor-built Worker checks both module hashes
before use. Five methods then use compiled WebAssembly, including the two #233
filters. The other eleven run through the existing local interpreter. The exported
plan binds both module digests. The public study exposes the forty F conditions.
Researcher-supplied modules stay separate from these trusted kernels.

Only the pinned single-channel 60 Hz profile sampled at 10 kHz is supported.
The native and browser interfaces consume consecutive samples in input order.
Check the time grid before calling the low-level ABI. Each invocation owns its
working arrays. Neither target needs training data, expected values, scenario IDs,
remote compute, a GPU or shared memory.

| Estimator | Samples | First attempted index | Update and invalid policy |
| --- | ---: | ---: | --- |
| Prony | 333 | 339 | Every tenth sample. Replace the last result, including a missing estimate. |
| Koopman | 250 | 0 | Zero-pad startup. Skip samples at or below 0.001 in absolute value. Hold on rejection. |
| ESPRIT | 167 | 169 | Skip samples at or below 0.0001 in absolute value. Hold on rejection. |

Indices are zero-based. Both rank-two methods use a ten-sample stride and
accept only the open 40–80 Hz interval. Koopman adds the frozen position-based
dither before constructing X and Y. A new stream starts with a missing frequency.
The browser wrapper offers `run(name, voltage)` and `run.stream(name)`. The latter
returns a function accepting successive Float64Array chunks and returning
`{values, flags}`. Calling the factory again starts an independent stream.

## Numerical method and limitations

Prony forms the 166 by 168 Hankel Gram matrix through diagonal updates. The
implementation uses Householder tridiagonalization, Sturm counts, and shifted
inverse iteration for up to four vectors. The relative singular cutoff is
10⁻⁶. The small least-squares problem uses the same cutoff. A complex shifted
QR iteration extracts the poles. The largest radius between 0.5 and 1.5
among eligible positive frequencies from 10 through 120 Hz wins. The reported
radius describes a pole, not the amplitude of the sampled voltage.

Squaring the data matrix can obscure weak modes. The solver corrects the weak
subspace against the original Hankel operator when the selected frequency
differs from the leading two-mode fit by at least 0.0001 Hz or that fit is
unavailable. A numerically unresolved fourth/fifth cut causes an abstention.
A pair of tones can produce multiple admissible poles. Matching only the pole
closest to 60 Hz would change the definition of P03.

Koopman and ESPRIT first iterate an orthonormal two-dimensional subspace.
A trace bound and a residual check control acceptance. If convergence is
uncertain, they use the dense spectral solver in the same library. Koopman
uses the one-column shift Y and ESPRIT the one-row shift of the left basis.
No operation substitutes the previous frequency for an expensive solve.

The ABI returns version 1. `ofb_subspace_run` takes the method number
(0 Prony, 1 Koopman, 2 ESPRIT), input pointer and length, absolute offset,
previous frequency, output pointer and count, and a byte flag buffer. Use
disjoint buffers. Prefix each input with exactly N−1 preceding values, padded
on the left at startup. Pass 1 to 8,001 new values within an 8,001-sample
record. Nonzero status indicates invalid arguments, dimensions or input.
A zero status does not imply that every output is finite.

| Flag | Meaning |
| ---: | --- |
| 0 | No attempt on this sample |
| 1 | Ordinary update |
| 2 | Prony residual correction or rank-two dense solve |
| 3 | Weak or unresolved excitation |
| 4 | Ambiguous rank-four cut |

The **historical replay** separately checks weak windows with the actual pinned
P03 cores. It tests Koopman excitation on observed samples, excluding artificial
zero padding. An invalid Koopman update holds the previous result. The two
historical ESPRIT exceptions must originate in P03 at the recorded indices.
The adapter logs logical attempts, source and position of exceptions, and full
speculative native work, including any discarded tail. The standalone module
never calls P03. Sparse impulsive N03 signals can cause repeated singular values,
different held outputs and different availability across SVD implementations.
Keep independent N03 results separate from the historical comparison.

## Reproduce

Use a trusted checkout and the same frozen inputs, library and environment as
[the #233 experiment](NATIVO233.md). Set PAPER, BASE, PIN, LIB and ZIG as
described there, and PRIOR to a verified guarded #244 replay directory.
Use fresh output paths, Docker with the pinned Emscripten image, Node with
Playwright and an installed Chromium. Set CHROMIUM_PATH when needed.

~~~sh
export PYTHONPATH=src OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMBA_NUM_THREADS=1
OUT=artifacts/337
python -m scripts.build338 --output "$OUT" --compiler "$ZIG" --docker
# Use solver.dll on Windows or solver.dylib on macOS.
python -m scripts.prony_prefix275 --paper-repo "$PAPER" --baseline "$BASE" --expected-sha256 "$PIN" --workers 12 --full --panel-library "$LIB" --portable-subspace "$OUT/solver.so" --output "$OUT/verified"
python -m scripts.poles337 --compiler "$ZIG" --output "$OUT/radii.csv"
python -m scripts.bench338 --baseline "$BASE" --expected-sha256 "$PIN" --output "$OUT/inputs"
node scripts/bench338.cjs "$OUT/inputs" "$OUT/subspace338.wasm" "$OUT/wasm.json" 12
python -m scripts.report339 --reference "$PRIOR" --optimized "$OUT/verified" --browser "$OUT/wasm.json" --manifest "$OUT/inputs/inputs.json" --binary "$OUT/subspace338.wasm" --output "$OUT/comparison"
SUBSPACE337_COMPILER="$ZIG" python -m pytest tests/test_subspace337.py tests/test_rank_two338.py tests/test_prony_poles.py tests/test_studies338.py tests/test_report339.py
~~~

Both CPU runs include 2,400 primary records and 300 controls. The CPU schedule
shares only byte-identical pre-event prefixes within a block. The audit compares
every finite report against the historical archive with
|Δf| ≤ 10⁻⁸ Hz + 10⁻¹⁰ |f| and identical validity masks and clocks. The reducer
also verifies the prior #244 run, demands exact agreement from the thirteen other
methods and rejects primary calls into historical subspace code. The radius
audit compares four updates (339, 3019, 3029, 7999) per primary record with
direct SVD. These 9,600 checks complement the full frequency comparison.

The standalone browser trial sends each worker only voltage. The parent grades
returned predictions against the pinned archive. It records every difference
in the controls and fails on any primary mismatch. Its elapsed time includes
file transfer, scheduling, computation, validation and logging after startup,
without prefix sharing. Worker times overlap. Do not compare the three-method
browser wall clock with the sixteen-method CPU campaign as a speedup ratio.
These are synthetic development measurements, not device certification.
