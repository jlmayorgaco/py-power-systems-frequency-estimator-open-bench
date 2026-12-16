# Registry scenario validation for 0.4.0

[Issue #195](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/195) covers full-length voltage generation. With seed 42, all 28 registered IDs produced finite single-channel observations. The 27 analytic cases contributed 780,000 samples. A simulated CSV supplied 600,001 more samples without frequency truth. This exercise measures generator coverage. It cannot establish estimator accuracy.

## Reproduce the full builds

Run from the source checkout after installing the project and its development dependencies. For an installed package outside the checkout, pass the path to the archived CSV explicitly. An absent file raises `FileNotFoundError`.

```python
from pathlib import Path

from openfreqbench.scenarios.matrix import build_case
from openfreqbench.scenarios.registry import ScenarioRegistry

source = Path("legacy_sgsma/chamorro_case7_3ph.csv")
for name in ScenarioRegistry.list_names():
    case = build_case(name, seed=42, playback=source)
    print(name, case.fs_hz, case.f_nom_hz, case.schema["input_kind"],
          case.v.shape, case.sample_valid.sum(), case.reference_valid.sum())
```

Give an estimator `case.v[:, 0]`, the sample timing and nominal frequency. Keep `case.schema`, the seed, event schedule, masks and reference arrays outside the estimator. The analytic frequency `case.f_true[i]` applies at `case.t[i]` in seconds. Phase uses radians and the regular rate of change of frequency uses Hz/s. An instantaneous phase offset has no sustained frequency change. The six tuning IDs retain their original permissions. The other 22 remain reserved for evaluation.

## Representative cases

Each synthetic generator uses 10,000 samples/s, the half-open interval from 0 to the listed duration, and peak voltage in per unit. Nominal frequency is 60 Hz except for `G1_E1_Pure_50Hz` and the playback configuration. The adapter uses the registered defaults with the common seed and the three specified sweep selections. For G5, `sweep_value` selects one trial. The G1 sweep varies noise within one trial.

| Registry ID | Seconds | Control |
| --- | ---: | --- |
| `G1_E1_Pure_50Hz` | 5 | 50 Hz sine |
| `G1_E1_1_Pure_60Hz` | 5 | 60 Hz sine |
| `G1_E2_Gaussian_Noise` | 2 | Gaussian standard deviation 0.01 pu |
| `G1_E2_Gaussian_Noise_Sweep` | 2 | Standard deviation grows linearly from 0 toward 0.20 pu |
| `G2_E1_FreqStep` | 1 | 60 to 61 Hz at 0.5 s |
| `G2_E2_FreqRamp` | 2 | +2 Hz/s from 0.5 s |
| `G2_E4_Voltage_Mag_Step_1pct` | 2 | +1% at 0.5 s |
| `G2_E5_Voltage_Mag_Step_10pct` | 2 | +10% at 0.5 s |
| `G2_E6_Freq_Step_60_to_59p5` | 2 | 59.5 Hz from 0.5 s |
| `G2_E7_Freq_Step_60_to_55` | 2 | 55 Hz from 0.5 s |
| `G2_E8_Fast_Ramp_plus5Hzs` | 3 | +5 Hz/s from 0.5 to 1.5 s |
| `G2_E9_Slow_Ramp_minus0p5Hzs` | 5 | −0.5 Hz/s from 0.5 to 3.5 s |
| `G3_E10_AM_Modulation` | 2 | 5 Hz envelope, depth 0.10 |
| `G3_E11_FM_Modulation` | 2 | 2 Hz modulation, ±0.5 Hz deviation |
| `G3_E12_Phase_Jump` | 2 | +0.5236 rad at 0.5 s |
| `G3_E13_Impulsive_Outliers` | 2 | Probability 0.05, signed exponential scale 5 pu |
| `G3_E14_Noise_Harmonics` | 2 | Harmonics 3, 5 and 7, total distortion 5% |
| `G3_E15_Noise_Interharmonics` | 2 | 135 and 210 Hz, each 0.05 pu |
| `G4_E16_Composite_Islanding` | 3 | −10% and +2 Hz/s from 0.5 s |
| `G4_E17_Multi_Event_Profile` | 4 | +5% at 0.5 s, +0.5 Hz at 1.5 s, SNR falls from 60 to 40 dB at 2.5 s |
| `G4_E18_Chamorro_Event` | 4 | Simulated phase A, both endpoints included |
| `G5_E19_Phase_Jump_Sweep` | 2 | π/4 rad at 0.5 s |
| `G5_E20_SNR_Sweep` | 2 | Gaussian standard deviation 0.05 pu |
| `IBR_Fault_v1` | 2 | 0.75 pu, π/4 rad, decaying DC and −2 Hz/s from 0.5 to 1.5 s |
| `IBR_MultiEvent` | 5 | 40° at 1 s, −6 Hz/s from 1.2 s, 80° and damped oscillation at 2.5 s |
| `IBR_Nightmare` | 5 | 60° at 0.7 s with fifth harmonic, 32.5 Hz interference and noise |
| `OOBIInterference` | 5 | 0.1 pu interference sweeping from 10 to 110 Hz |
| `UnbalancedSag` | 5 | Phase A, cosine convention. Only B and C sag from 0.5 to 1 s |

The single-phase projection of `UnbalancedSag` cannot test sensitivity to the B and C voltage dip. The public three-phase builder retains all three columns. A matrix run may select a shorter interval, which must be reported separately.

## Playback provenance

The repository file `legacy_sgsma/chamorro_case7_3ph.csv` has SHA-256 `504305c01e2facb09aa2db8311ea1eae378d7fba26a974fdf9e2dade7afeae2c` after converting CRLF to LF. Its header gives `Tiempo,Va,Vb,Vc`. The adapter uses the first two columns and preserves the original voltage scale. It checks all time increments and infers 150,000 samples/s from 600,000 intervals over 4 s. The maximum timestamp difference from the ideal grid is below 4 × 10⁻¹⁵ s.

The nominal setting of 50 Hz follows `legacy_sgsma/chamorro_run.py`. The strongest Fourier bin of the first second of raw phase A is 75 Hz. Neither value supplies a validated frequency trajectory. All playback reference arrays contain NaNs. Exclude this case from accuracy scores. The adapter recognizes the archived simulation by content. A different CSV has unknown provenance unless the caller declares `playback_kind` as `fixture`, `simulated` or `measured`. A generated three-row fixture at 1 kHz checks that a nonzero time origin survives parsing. No field recording was used.

## Verification

The validation checkout was based on `bcfd2afaa2d2f989ca6d8e0fbe046edf7ca98d3c` with the scenario changes for #195. Python 3.13.9 and NumPy 2.5.5 ran on Windows. The tests compare repeated builds, the selected sweep values, analytic amplitude and phase controls, noise levels, event timing, invalid inputs, playback identity and tuning restrictions.

```sh
python -m pytest -p no:faulthandler -rs tests/unit/scenarios tests/unit/core/test_tuning_firewall.py tests/unit/test_registry_contract.py tests/unit/cli tests/integration/test_cli_run.py tests/integration/test_legacy_cli.py tests/integration/test_profile_cli.py tests/integration/test_study_cli.py tests/smoke/test_cli_doctor.py tests/integration/test_scenario_method_runner.py tests/integration/test_paired_ibr.py
python -m mypy src/openfreqbench/scenarios
python -m ruff check src/openfreqbench/scenarios tests/unit/scenarios
```

The test selection passed 313 checks and skipped the optional live feeder check because no IEEE 13-bus model, regulator or bus was configured. The temporary two-bus OpenDSS fixture passed. Mypy checked 54 source files without errors. Ruff and the pre-commit hooks passed for the changed scenario code and tests.

The 0.4.0 reference uses exact phase integrals for bounded ramps, sinusoidal frequency modulation and the damped transient. This changes those waveforms relative to the earlier rectangular integration. Across 779,923 synthetic intervals, the checks excluded the two intervals touching each declared event and compared first differences with the mean of the two endpoints. The maximum absolute phase-derived frequency discrepancy was 5.05 × 10⁻⁷ Hz or less against a 10⁻⁶ Hz tolerance. The corresponding RoCoF discrepancy was below 1.03 × 10⁻⁵ Hz/s against a 2 × 10⁻⁵ Hz/s tolerance. The finite-difference tolerances cover curvature between adjacent samples.
