# Frequency screens and EMT

These experimental commands run locally from a source checkout. The first asks how much the output available at a reporting instant differs from a programmed frequency. The second asks what a voltage transient can do to the reported estimate while an ideal source holds 60 Hz.

## Frequency and ROCOF

```sh
python -m pip install -e .
ofb iec-screen --output artifacts/screen
ofb iec-screen --nominal 60 --class P --method TFT --method ZeroCrossing --output artifacts/p60
```

Use a fresh output directory for each run. The first screen covers all four profiles. The second selects one profile and two methods. Inspect `reports.csv` for every scheduled report and `summary.json` for the schedule, input, reference and configuration digests, validity, bias, RMS, maximum absolute error and count outside the limit.

### Implemented profiles

The software screens phase A against selected limits mapped to [IEC/IEEE 60255-118-1:2018](https://webstore.iec.ch/en/publication/28722), sections 6.3 and 6.5, tables 3, 6 and 7. An authorized reader still needs to verify the clause mapping. These software results cannot establish device conformity.

Limits are shown as **steady / ramp**. Each row covers three tones (low endpoint, nominal and high endpoint) and both ramp directions. The exclusion applies at each ramp edge only.

| Class | Nominal / reports per second | Sample rate | Offset | FE (mHz) | Direct RFE (Hz/s) | Excluded reports per edge | Tests |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| P | 50 Hz / 50 | 8,000 Hz | ±2 Hz | 5 / 10 | 0.4 / 0.4 | 2 | [Grid][grid] · [CLI][export] |
| P | 60 Hz / 60 | 9,600 Hz | ±2 Hz | 5 / 10 | 0.4 / 0.4 | 2 | [Grid][grid] · [CLI][export] |
| M | 50 Hz / 50 | 8,000 Hz | ±5 Hz | 5 / 10 | 0.1 / 0.2 | 7 | [Grid][grid] · [CLI][export] |
| M | 60 Hz / 60 | 9,600 Hz | ±5 Hz | 5 / 10 | 0.1 / 0.2 | 7 | [Grid][grid] · [CLI][export] |

[grid]: https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/main/tests/unit/test_iec_2018.py
[export]: https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/main/tests/integration/test_iec_screen.py

Each grid uses the following timing and scoring rules.

1. Supply 160 samples per report with unit peak voltage. Start at zero cosine phase. Keep one second of initial conditions outside the scoring grid.
2. Measure each of three constant tones for five seconds including both endpoints. Apply two continuous ramps of +1 and −1 Hz/s by integrating frequency for phase. Extend the ramps on both sides by the exclusion duration so the scored reports still cover the full span.
3. Use the latest causal output on each scheduled tick, including held estimates. No latency optimization or retrospective shift is applied. A window centred on an earlier instant can produce appreciable tracking error on a ramp.
4. FE is the estimate minus the reference in mHz. RFE compares directly supplied ROCOF to the known slope in Hz/s. Missing values reduce coverage. Only a complete grid can be within the limit. The comparison allows 10⁻¹⁰ in the displayed unit for subtraction roundoff.

**Outside this screen.** A request for total vector error (TVE) at 30 reports/s is unsupported. The screen omits complex phasors, other reporting rates, instrument synchronization, communications latency, other influence quantities and measurement uncertainty. It uses neither the historical `dynamic` threshold of 2.3 Hz/s in `metrics.compliance` nor exploratory RMSE rankings to decide whether a case meets a limit.

### Observed results

In a run with default configurations each method saw 20 cases. They include shared nominal controls across classes. These deterministic checks cannot establish statistical superiority.

| Method | FE within limit | RFE within limit | RFE unavailable |
| --- | ---: | ---: | ---: |
| DynamicPhasor | 4/20 | 8/20 | 0 |
| TFT | 4/20 | 8/20 | 0 |
| ZeroCrossing | 12/20 | 0/20 | 20 |

On the rising P-class ramp at 60 Hz, maximum absolute FE reached 59.90 mHz for DynamicPhasor, 59.53 mHz for TFT and 13.05 mHz for ZeroCrossing. All three exceeded 10 mHz. The window methods have 512-sample windows and a 256-sample hop. At 9,600 samples/s, the centre of a newly available frame is already 26.61 ms old.

![Signed frequency and ROCOF errors during the rising ramp. Both window estimators lag the frequency, with an initial ROCOF error.](assets/frequency-screen.svg)

For the Taylor basis, the complex cosine coefficient is `X = A − jB`. The quadratic coefficient must be doubled to obtain the second derivative. Both window methods now use the imaginary part of `X″/X − (X′/X)²`, divided by 2π, for ROCOF. Frames with insufficient amplitude are invalid. The UKF now uses columns of the lower Cholesky factor. Its default response still needs investigation in [#212](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/212).

## Coupled line transient

Install [ngspice](https://ngspice.sourceforge.io/download.html) separately. Supply its executable path. From the repository root, reproduce the [full feeder snapshots](dev/ieee13.md) first. Only the acquisition step requires access to the upstream source files.

```sh
python -m pip install -e ".[opendss]"
python scripts/ieee13_case.py --output artifacts/regulator
ofb ieee13-emt --feeder artifacts/regulator --ngspice /path/to/ngspice --output artifacts/line
python scripts/plot_protocols.py --screen artifacts/screen --emt artifacts/line --output artifacts/figures
```

On Windows the executable may be named `ngspice.exe`. The optional live integration test uses `OFB_NGSPICE`. A missing executable or mismatched feeder digest stops the experiment. The plotting recipe checks CSV digests and writes PNG, SVG and PDF.

The [pinned DSS-Extensions circuit](https://raw.githubusercontent.com/dss-extensions/electricdss-tst/3b208397160213cae4a9e2d0a7d1aa3528ce26e1/Version8/Distrib/IEEETestCases/13Bus/IEEE13Nodeckt.dss) defines line 650632 between RG60 and 632. The reduced model uses the 2,000 ft length and the full symmetric resistance and reactance matrices from mtx601. It converts reactance to inductance at 60 Hz. It omits the rest of the feeder, shunt capacitance, transformers and control action. The line parameters are frequency independent.

The three source phases have unit peak and offsets of 0°, −120° and +120°. Grounded resistive loads of 4, 6 and 5 Ω are experimental choices. Start at zero line current. Between 200 and 300 ms phase A falls to 0.65 pu. The netlist uses a 1 ns transition. The analytic solution uses an ideal step and continuity of inductor current.

![Simulated voltage sag and three causal estimates relative to a fixed source. The largest excursions occur near switching.](assets/line-emt.svg)

The circuit equation is `L di/dt + (R + D)i = v`, with diagonal load resistance `D`. ngspice uses mutually coupled inductors and current-controlled voltage sources for mutual resistance. An independent analytic solution combines the sinusoidal particular solution with decaying natural modes. A third check integrates the differential equations with SciPy DOP853.

- Sample at 9,600 Hz including startup. Compare the analytic voltages with linear interpolation of adaptive solver samples. The maximum internal steps are 26.04 and 13.02 µs. The fine solution must have lower RMS error on every phase, RMS at most 5 × 10⁻⁶ pu and peak at most 5 × 10⁻⁵ pu. These are project regression tolerances.
- With ngspice 41, the largest fine-grid discrepancy was 6.13 × 10⁻⁶ pu. During the sag the absolute departures from the source reached 0.239 Hz for DynamicPhasor, 0.230 Hz for TFT and 0.273 Hz for ZeroCrossing. These are responses to a simulated disturbance. No independent local frequency trace is available.
- Inspect `line-4.cir`, `line-8.cir`, `voltages.csv`, `estimates.csv` and `summary.json`. The maximum departures use half-open windows of 100 ms before, during and after the event.

## Restart a matrix

```sh
ofb matrix run --method TFT --method ZeroCrossing --scenario G1_E2_Gaussian_Noise --trials 60 --seed 6150 --workers 3 --checkpoint-dir artifacts/saved --output artifacts/first
ofb matrix run --method TFT --method ZeroCrossing --scenario G1_E2_Gaussian_Noise --trials 60 --seed 6150 --workers 1 --checkpoint-dir artifacts/saved --output artifacts/replayed
ofb matrix verify artifacts/replayed
```

If interrupted, repeat the first command with the same plan and checkpoint directory. A complete output directory is immutable. For a second export, choose a new output path as in the second command. Keep checkpoints outside the output directory and use one writer. The process saves each completed scenario and seed as a group using an atomic directory rename. Any group still in flight at interruption can run again. Invalid and failed observations retain their status.

The restart identity includes the plan, package source, runtime versions, external playback and model file digests. Use trusted local checkpoints. A hash detects corruption and cannot authenticate an untrusted result. Keep inputs unchanged during the run. Choose a fresh cache after modifying inputs, code or runtime. The parent queues up to two groups per worker and retains the final aggregate rows in memory. The queue bound does not cap total memory for very large exports.
