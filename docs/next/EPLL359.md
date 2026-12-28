# EPLL capture near the lower frequency limit

[Issue #359](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/359) · [Paired observations](evidencia/epll359/pairs.csv) · [All summaries](evidencia/epll359/summary.csv) · [Ablations](evidencia/epll359/ablation.csv)

## Use and scope

The historical algorithm can settle near 40 Hz on a clean 50.5 Hz sine while marking every late output valid. To try the alternative on a near-nominal frequency experiment, set the following estimator parameters in a separate recipe.

```yaml
estimators:
  - id: EPLL
    params:
      fs: 10000
      nominal_hz: 50
      capture_policy: scaled-amplitude-v1
```

The default remains `legacy-v1`. It uses the numeric amplitude gain of 0.5 per sample. The opt-in interprets the same number as a rate in inverse seconds and multiplies it by the sampling interval, giving a step of 0.00005 at 10 kHz. Both variants use the same frequency limits, initial amplitude and phase, phase and frequency gains, and warm-up. A valid output means the estimate is in band after warm-up. It does not imply lock.

Use the alternative only after considering the cost in amplitude response and capture time. These are post-hoc synthetic diagnostics, separate from the original [nominal frequency study](protocols/nominal340.json). No published control, tuning grid or measurement limit changes.

## Why the result approaches 40 Hz

For the 50 Hz start at 180°, the legacy estimate reaches 44.895 Hz after 0.5 s. The minimum to that point is 44.845 Hz. The drift therefore precedes contact with the 40 Hz floor. Lowering only the floor to zero in a diagnostic instance produces a late mean near 25.25 Hz, half the input frequency. This also happens at 45 Hz and 0° and at 60 Hz and 270°.

Keeping the floor at 40 Hz and freezing the amplitude at 1 pu removes the large late error in those three cases. A small nonzero step also recovers frequency. The observations implicate the coupling between the fast amplitude update and phase and frequency feedback. The clamp limits the drift. The experiment does not prove stability or characterize every attraction region.

## Paired results

The clean sweep uses a 1 pu sine at 50.5 Hz for three seconds, 12 phases from 0° to 330° in 30° increments and six starts. The noisy cases reuse the 20 original voltage realizations per condition from #340, split 340200. Both arms receive the identical record. Each RMSE uses all 2,000 samples of the final 200 ms, starting at 2.8 s for the clean sweep or 0.8 s for the one-second records. The script stops on any nonfinite error or invalid output in a scored window.

| Input and start | Pairs | Legacy mean / median / maximum (Hz) | Scaled mean / median / maximum (Hz) | Scaled worse |
| --- | ---: | ---: | ---: | ---: |
| Clean, 45 Hz | 12 | 10.408 / 10.407 / 10.418 | 0.000928 / 0.000780 / 0.001978 | 0 |
| Clean, 50 Hz | 12 | 5.203 / 5.199 / 10.414 | 0.000393 / 0.000239 / 0.001197 | 6 |
| Clean, 60 Hz | 12 | 0.867 / <0.000001 / 10.404 | 0.002541 / 0.002436 / 0.003399 | 11 |
| Near 50 Hz, 40 dB, 50 Hz | 20 | 4.344 / 1.949 / 10.639 | 0.001295 / 0.001156 / 0.003061 | 1 |
| Near 50 Hz, 40 dB, 60 Hz | 20 | 0.015538 / 0.011575 / 0.085329 | 0.014708 / 0.008767 / 0.042886 | 6 |
| Near 60 Hz, 40 dB, 60 Hz | 20 | 3.564 / 0.647 / 10.692 | 0.001039 / 0.000850 / 0.002321 | 1 |
| Ramp, 60 Hz | 20 | 0.114415 / 0.114812 / 0.126354 | 0.125766 / 0.120612 / 0.161642 | 18 |

“Worse” counts a rise in RMSE greater than 0.000001 Hz, matching the numerical tie tolerance in #340. A few large failures dominate the mean. For example, at the 60 Hz start the scaled variant improves the worst case while losing on eleven other phases. The 10 Hz diagnostic threshold was exceeded in 19 of 72 clean late windows with the default and zero with the opt-in. It has no normative meaning.

![Clean-tone phase sweep at two time windows. The scaled variant avoids the large late errors but takes longer to acquire from 70 Hz.](evidencia/epll359/capture.svg)

## Counterexamples

- Starting at 70 Hz, every scaled clean run has more than 10 Hz RMSE from 0.8 to 1 s. All twelve fall below 0.015 Hz by 2.8 to 3 s. At 0.8 pu and phase 0°, late error instead rises from 0.00853 to 5.25642 Hz.
- At a 60 Hz start on a 60 Hz sine with phase zero, a step from 1 to 0.5 pu at 1 s raises the late amplitude RMSE from 0.000104 to 0.310806 pu. Frequency RMSE rises from 0.000359 to 0.015081 Hz. With phase aligned, the average squared sine is about one half. A small 0.5 per second gain then gives a local amplitude time constant of about four seconds.
- On weak 50 Hz tones started at 60 Hz, even the scaled mean late error exceeds 8 Hz. A successful clean-tone trial cannot qualify the method for low voltage, transients or arbitrary starting conditions.

## Reproduction

Use the repository development environment with NumPy, pandas, threadpoolctl and Matplotlib. Keep the saved inputs unchanged.

```sh
python -m scripts.epll359 --workers 4 --output artifacts/epll359
python -m pytest tests/unit/estimators/test_epll.py tests/unit/test_policy_identity.py
```

The 394 paired runs comprise 72 clean sweeps, 320 runs from eight conditions at two starts and 20 blocks, and two stress cases. The clean sweeps also contribute a second window, giving 466 paired rows. In the clean rows `block` times 30 gives degrees. In the #340 rows it is the original zero-based block number. The ablation file holds 18 separate diagnostic runs that vary the amplitude step and lower frequency bound. The cases were selected after inspecting prior results and require independent confirmation before any default change.
