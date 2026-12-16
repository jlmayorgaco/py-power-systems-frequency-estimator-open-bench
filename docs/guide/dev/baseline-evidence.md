# Baseline and pilot evidence

This evidence is produced locally with `scripts/profile_pilot.py`. It reuses
`scripts/profile_estimators.py` for the FFTPeak and Goertzel frame baselines and
the frozen six-method recipe in `examples/pilot_6x8.yaml`. It does not change
estimators or insert reference values. Raw outputs are `fft_goertzel/profile.csv`,
`pilot-results.json`, and `pilot-profile-evidence.json` under the requested new
output directory.

Run it with:

```powershell
.venv-ofb/Scripts/python.exe scripts/profile_pilot.py --output artifacts/pilot-profile
```

The script refuses an existing output directory. It keeps observed values in
the JSON output and attaches status strings to unavailable fields. Timings are
local observations, including timer instrumentation overhead; they are not
cross-machine guarantees.

## Methods and timing evidence

| Method | Category and identity | Latency evidence or assumption | Relevant checks |
| --- | --- | --- | --- |
| FFTPeakEstimator | Windowed spectral FFT baseline; `test_frame_controls.py` | Algorithmic group delay for the symmetric window is `(N−1)/(2 fs)`. The smoke recipe uses `N=240`, `fs=2400 Hz` (49.79 ms). `avg_tte_ms` is separately observed wall service time. | `test_frame_controls.py`, `scripts/profile_estimators.py`; FE p95 and finite interval-slope error in profile CSV. |
| GoertzelEstimator | Narrowband Goertzel projection of the sinusoidal recurrence; `test_frame_controls.py` | Same symmetric window group-delay assumption as FFTPeak. `avg_tte_ms` is a separate wall measurement. | `test_frame_controls.py`, `scripts/profile_estimators.py`; 10/20/30 dB fixed-seed smoke rows. |
| ZeroCrossing | Time-domain Q1; pilot recipe validation `NEXT-009` | Instrumented scalar `update_wall_tte_ns.p95` is service time only. End-to-end latency remains unavailable without per-frame `t_delivery`. | `test_zero_crossing.py`, `test_zero_crossing` parity/noise check, `test_pilot_stability.py`. |
| EKF_Freq | State-space Kalman tracker; `NEXT-045` | Instrumented update service time is reported. No delivery timestamp is stored, so fairness latency is unavailable. | `test_ekf_freq.py`, `test_ekf_freq_pilot.py`, `test_pilot_stability.py`. |
| IpDFT | Causal interpolated DFT; `NEXT-046` | The recipe validates steady sine only. Its profile TTE does not establish represented-time delay or end-to-end delivery latency. | `test_ipdft.py`, `test_pilot_recipe.py`. |
| TFT | Taylor-Fourier tracker; `NEXT-047` | Instrumented update time is not an algorithmic or delivery-latency bound. | `test_tft.py`, `test_pilot_recipe.py`. |
| RLS | AR(2) recursive least squares, validated decimation 10; `NEXT-048` | The pilot freezes `lam=0.99`, `win_smooth=20`, `decim=10`. Service time is observed; end-to-end latency is unavailable. | `test_rls.py`, `test_pilot_recipe.py`. |
| SOGI_PLL | SOGI phase-locked loop v1; not SOGI_FLL or SRF_PLL; `NEXT-049` | Instrumented update service time is reported. No direct RoCoF or delivery-time series is present in the pilot result. | `test_sogi_pll.py`, `test_sogi_pll_pilot.py`, `test_pilot_recipe.py`. |

The pilot evaluates only methods and disturbance families declared eligible in
the recipe. Its results are per seed, with the same signal/reference identity
for paired methods. `test_pilot_stability.py` repeats the one-seed pilot and
compares its stable per-case identity, frequency RMSE, bias, and coverage.

## Metric availability

The frame baseline records `fe_abs_p95_hz`, `interval_rfe_abs_p95_hz_s`,
`alg_latency_s`, `avg_tte_ms`, and `avg_cpu_ms`. The reported interval slope
error is the derivative of frequency error over a finite interval; it is not an
instantaneous RoCoF estimate. The estimator output does not include a separate
RoCoF trace.

The six-method pilot records frequency RMSE, bias, coverage, signal identity,
and per-seed eligibility. It does not persist direct RoCoF, frame delivery
timestamps, or per-method RSS. `profile_pilot.py` adds observed wall-time
around each scalar update and a process-scope RSS peak, then marks fairness
latency and per-method RSS as unevaluable. A process-wide RSS value is not
attributed to individual estimators. Missing metrics remain null and cannot be
treated as a fairness pass.

See [metric definitions](fairness.md) and
[resource budget examples](fairness-examples.md) for the exact p95 delivery
latency and RSS requirements. The current [pilot results](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/codex/openfreqbench-relaunch/docs/next/pilot.md)
explain the validation matrix and exclusions. The existing
[estimator lifecycle guide](estimators.md) describes update timing and
algorithmic latency.

## Test and measurement scope

`tests/unit/estimators/test_pilot_stability.py` runs the frame smoke profile at
30, 20, and 10 dB SNR and checks finite FE and interval-slope metrics. It also
checks deterministic results for the same pilot seed and verifies that
unavailable RoCoF, delivery latency, and per-method RSS stay unevaluable.
Existing `test_frame_controls.py`, six method-specific test files,
and `test_pilot_recipe.py` cover estimator behavior and recipe validation.

Fairness uses the delivery p95 and per-run RSS from
`metrics/resource_summary.py`; the profiling script does not synthesize those
values from update times or algorithmic window delay. Until the producer stores
delivery timestamps and estimator-scoped RSS, those fairness columns remain
unavailable rather than pass/fail assertions.


## Stationary noise diagnostic

Run `python scripts/evaluate_stability.py --output artifacts/stability`.
At each SNR (10, 20 and 30 dB) all twelve controls receive the same
two-second 60 Hz record. Each level has its own fixed seed. Seven reporting
instants are scored after 600 ms warm-up. A frequency difference over 200 ms
measures an average slope. Only adjacent valid reports contribute.
`--max-missing` sets the missing fraction allowed per method, default zero.

Inspect `report.md`, `scores.csv` and the individual observations in
`report.json`. CPU times below the clock resolution are unavailable.
The numbers include updates over the whole record. Different window
supports and reporting rates preclude interpreting these as delivery times.
The 10 dB RLS run hit a 40–80 Hz range boundary at all seven scoring
instants. Its RMSE was 20 Hz while the slope error was zero. Finiteness
and a flat trace alone cannot establish accuracy. This diagnostic does
not change the six-method pilot eligibility matrix.
