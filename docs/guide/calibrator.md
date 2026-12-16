# Phase A against a laboratory setpoint

How closely does frequency derived from the ELCOM ENA460 PMU's phase A voltage follow a programmed 50 Hz source? The first complete steady-state export gives five seconds of observations. **The source log marks the test `Fail`** (`211012151559_Results.log`, entry `20211012152515`). We retain the entire run, including its status. A successful numerical reproduction says nothing about whether the device passed the original test.

## Reproduce from a checkout

Martin Šíra, Czech Metrology Institute, [*Dataset of PMU calibrator calibration*][source], version 1, 20 June 2022, [CC BY 4.0][license]. The table below derives new frequency differences from that dataset. Keep the original files under the ignored `artifacts/` directory.

Use a shell with curl, md5sum and 7-Zip. The archive `211020_pmu_calibrator_calibration.7z` is 1,693,580,168 bytes. Check Zenodo's MD5 before extraction. The verified SHA-256 is `33f085df03940d832f4cedd9a15404a0eee4493941b11b921c2c4b6b00064f70`. Only CSVs are needed. No software from the archive runs.

```sh
python -m pip install -e .
mkdir -p artifacts/cmi
curl -fL -o artifacts/cmi/cmi.7z https://zenodo.org/api/records/6670032/files/211020_pmu_calibrator_calibration.7z/content
echo 'efff4750ae3fad66234a2a650c8ed816  artifacts/cmi/cmi.7z' | md5sum -c -
7z x artifacts/cmi/cmi.7z -oartifacts/cmi/external 'ENA460_ELCOM_ENA460-PMU_EVIP110487-1_F050_Fs50_M/RawData/SteadyState/*.csv'
python -m scripts.cmi_reference artifacts/cmi/external
```

Repeat the last command offline. The adapter verifies the SHA-256 of each selected measurement and parameter CSV before parsing. It prints both digests and aggregate JSON. The measurement name is `20211012152515_PMU_Interactive_SteadyState.csv`. Its companion has the suffix `_Parameters.csv`.

## What was compared

- Read `PMU_TimeStamp` and compute electrical degrees with `atan2(PMU_VPhaseA_Imaginary, PMU_VPhaseA_Real)` in the nominal 50 Hz rotating frame. Only phase and timing enter the estimators. Ignore `PMU_FREQUENCY`, error fields, other phases and unused sequence fields with missing values.
- The test file pairs `True_TimeStamp` with `True_FREQUENCY`. Every value matches the configured `Fin` of 50 Hz. Treat this as a **setpoint** supplied independently of the phase calculation. The parameters `F0` and `Fs` give 50 Hz nominal and 50 reports/s.
- Use the filename date and the two matching clock labels in `[H]HMMSS.fffffff`, with integer nanoseconds from midnight on 12 October 2021. The filename clock is two hours ahead of the embedded clock. We infer no time zone and apply no shift. On the 20 ms grid, 30 tags per channel are exact and 221 are 100 ns late. Subtract 100 ns only from the latter. Reject any other residual or mismatch between the raw tags. This convention does not measure clock accuracy.

Both channels cover 13:25:15.300 through 13:25:20.300 after conversion, with 251 frames each. Four of 250 midpoints lack six frames of support. There are zero missing frames, gap exclusions or out-of-range exclusions. The 246 remaining midpoints from 13:25:15.350 to 13:25:20.250 use linear interpolation. Subtract the setpoint from the estimate. All four statistics are in **mHz**.

| Phase method | Data age | Bias | Mean absolute | RMS | 95th percentile absolute |
| --- | ---: | ---: | ---: | ---: | ---: |
| Single increment | 10 ms | 0.003638 | 0.866133 | 1.069154 | 2.153252 |
| Five-frame slope | 50 ms | 0.003056 | 0.153193 | 0.192220 | 0.390543 |

The separate audit checks the uninterrupted grid and exact pair count. It computes the center increment from a conjugate phasor product and averages adjacent five-point least-squares slopes of unwrapped radians. Since the setpoint equals nominal, these angular rates divided by 2π give differences directly in Hz. All eight statistics agreed within 0.000001 mHz, an absolute **numerical tolerance**. The largest observed discrepancy was about 2.1 × 10⁻¹² mHz. Overlapping windows are dependent.

## Invalid controls

```sh
python -m scripts.cmi_reference artifacts/cmi/external --wrong-date
```

Expect exit code 2 and `No common midpoint`. The 251 setpoints from `20211014112324` span 09:23:24.300 to 09:23:29.300 on 14 October. They have zero overlap with the 12 October phase. The calendar dates remain intact even for equal-length exports.

A second check uses `python -m scripts.check_kios_overlap --download` for the [KIOS deposit][kios]. PMU1 and PMU2 each contain 30,001 rows and share zero timestamps. The [field study](field-pmu.md) compares channels of one instrument.

## Limits of the evidence

[Šíra and Mašláň, sections II and V–VI][paper], describe a Fluke 6105A/6135A source and a separate NI 5922 digitizer with an FS740 time standard. Their published uncertainty budget concerns the digitizer-based vector measurement. They excluded the connected PMU readings from that calibration. This replay uses the PMU export alone. It lacks a synchronized independent measurement of frequency at the PMU terminals, a verified clock offset and an uncertainty budget for the derived differences. Source realization, wiring, timing and PMU filtering may all contribute. Frequency uncertainty remains unknown (`null`). These results support neither traceable accuracy nor a standards certification.

[source]: https://doi.org/10.5281/zenodo.6670032
[license]: https://creativecommons.org/licenses/by/4.0/
[paper]: https://doi.org/10.21014/tc4-2022.08
[kios]: https://doi.org/10.5281/zenodo.8343635
