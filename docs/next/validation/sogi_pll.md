# SOGI-PLL pilot provenance and limits

## Reference, source and license

The adapted reference is `src/estimators/sogi_pll.py` from P03 commit `d5abb987b2c3f0710a7efc69a446fa526abdae47` (source SHA-256 `2db12c14fc4b832af452852c72cdd0a32b135d6aa45a91f4e75e759de1500b2d`). The P03 repository's `LICENSE` declares MIT, copyright (c) 2026 Juan Lugo. MIT is compatible with this repository's Apache-2.0 license; this estimator retains the P03 MIT attribution and notice below. The reference used in the design is Ciobotaru, Teodorescu and Blaabjerg, “A New Single-Phase PLL Structure Based on Second Order Generalized Integrator,” IEEE PESC 2006, DOI [10.1109/PESC.2006.1712021](https://doi.org/10.1109/PESC.2006.1712021). The P03 source is available at the pinned [revision](https://github.com/jlmayorgaco/paper-P03-sgsma-frequency-estimators-benchmark/blob/d5abb987b2c3f0710a7efc69a446fa526abdae47/src/estimators/sogi_pll.py).

The port does not import P03, its package, Numba, or its estimator base class. The implementation is isolated as `SOGI_PLL`, and the local `SOGI_FLL` and `SRF_PLL` identifiers remain distinct. The adapted numerical structure is MIT-covered; retain this notice when redistributing it.

```text
MIT License

Copyright (c) 2026 Juan Lugo

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Topology differences

- `SOGI_PLL` uses a second-order SOGI state-space QSG, normalized q-axis phase error, PI frequency loop with integrator clamping, VCO phase, and first-order output smoothing. Its PI gains are computed from `settling_time_s`, damping ratio, and independent gain scales.
- `SOGI_FLL` uses the local SOGI states with a cross-product frequency-locked adaptation. It has no PI phase detector/VCO loop, and its frequency response and phase output are not interchangeable with SOGI-PLL.
- `SRF_PLL` is also broadly a SOGI-QSG plus dq/PI PLL. It remains a separate implementation with its own state realization, initialization, gain defaults, and no output smoothing. This pilot does not claim equation-level identity between the implementations.

## Tested contract

The portable regression test uses synthetic single-phase signals: 60 Hz start, ±1 Hz frequency steps, and a 45 degree phase jump. It computes per-implementation coverage, warm-up delay, RMSE and bias over the same windows. The one-cycle startup mask is not a claim that loop transients have settled. Step and phase-jump recovery are measured separately from availability. Replacing output with constant nominal is a negative control.

The current default 60 Hz gains are a pilot configuration only. Results do not establish a validated 50 Hz profile, harmonic rejection, noise robustness, RoCoF accuracy, deadline compliance, or equivalence with P03 output. Do not promote this method into a confirmed benchmark without those checks.
