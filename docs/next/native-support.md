# Optional native kernels

OpenFreqBench's C++ kernels are optional. The pure Python wheel installs and runs
without a compiler or native library. Native execution is opt-in: build the ABI 1
library with `python scripts/build_native.py`, then set `OFB_NATIVE_LIBRARY` to
the exact library file before selecting the native runner. A missing path, missing
symbol, or incompatible ABI is an error; the runner never silently falls back.

The build script uses strict floating-point settings (`/fp:strict` with MSVC, or
`-fno-fast-math -ffp-contract=off` with GCC/Clang). ABI tests compare both native
kernels with the Q1 Python estimators, including non-contiguous input, reset
boundaries, short prefixes, masks, and invalid arguments.

The `Optional native kernels` workflow builds on Windows/MSVC, Linux/g++, and
macOS/Clang at the minimum and maximum supported Python versions. Its pure-wheel
job runs and verifies a Python-only study, then reads the generated CSV without
loading the native adapter. An Ubuntu diagnostic job runs the integration suite
with AddressSanitizer and UndefinedBehaviorSanitizer. Compiler versions, flags,
test logs, and binary SHA-256 hashes are retained as workflow artifacts for 14 days.

The sanitizer job and native matrix validate development builds; they do not
publish or promise prebuilt native packages. Binary distribution remains a
separate release decision.
