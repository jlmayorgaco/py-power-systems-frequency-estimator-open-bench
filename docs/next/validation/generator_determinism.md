# Synthetic generator determinism

`tests/unit/scenarios/test_generator_determinism.py` hashes numerical outputs,
not metadata: signals are converted to contiguous little-endian float64 bytes;
truth hashes include the ordered column names and float64 representations of
each truth column. The combined realization hash is SHA-256 over the signal
and truth hashes. This avoids claiming a changed realization solely because a
seed field in metadata changed.

Step, ramp, chirp, and distorted-tone generators are deterministic analytic
signals and intentionally do not vary with a seed or add noise by default.
The tests activate explicit seeded noise to verify same-seed identity and
different-seed signal variation while the physical truth arrays remain
unchanged. White, pink, and AR(1) noise paths are covered. These are local
synthetic reproducibility checks, not cross-platform guarantees for different
floating-point libraries or architectures.
