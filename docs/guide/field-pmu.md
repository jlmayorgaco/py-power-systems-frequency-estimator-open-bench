# Frequency agreement on a field PMU

A ten-minute substation record offers two views of frequency. We derive one from phase A voltage angles and compare it with the frequency channel reported by the same phasor measurement unit (PMU). Both can share filtering, timing and measurement errors. Their difference measures agreement. There is no independent frequency reference in this recording.

## Results

Across 30,001 reports there were 29,996 common evaluation instants. Four boundary midpoints lacked the full six frames of support. No reports were missing and no windows crossed gaps. Differences are in millihertz (mHz), with the instrument reading subtracted from the estimate.

| Phase method | Data age | Bias | Mean absolute | RMS | 95th percentile absolute |
| --- | ---: | ---: | ---: | ---: | ---: |
| Single increment | 10 ms | 0.000022 | 0.400285 | 8.043042 | 0.686111 |
| Five-frame slope | 50 ms | 0.000030 | 0.736615 | 5.521356 | 1.542361 |

The increment gives the smaller typical difference and requires less waiting. The slope gives the lower RMS, a metric more sensitive to large differences. Keep both results when choosing a metric for a particular application. Adjacent windows overlap, so the frame count cannot be treated as an independent sample size.

[Download the aggregate JSON](assets/pmu-agreement.json)

## Reproduce the comparison

The 0.3.0 package includes the PMU command. The acquisition and independent audit scripts require a **source checkout**. From the repository root, use Python 3.10–3.13 with a fresh virtual environment.

```sh
python -m pip install -e .
python scripts/fetch_pmu_record.py --download
python scripts/fetch_pmu_record.py --verify
ofb pmu artifacts/pmu-source/pmu1.csv -o artifacts/agreement.json
python scripts/audit_pmu_record.py artifacts/pmu-source/pmu1.csv --check artifacts/agreement.json
```

Only the acquisition step downloads a recording. The CLI reads a local CSV and produces aggregates. Omit `-o` to print the summary or choose an unused filename. The separate auditor fits lines with least squares and checks the digest, pair count and all eight statistics within 0.000001 mHz.

## Timing and assumptions

We interpret the first voltage group’s phase A angle as degrees relative to 50 Hz, with 20 ms between frames. The headers repeat for two channel groups and do not state units or time zone. We use the first angle at column index 2 and the frequency in Hz at index 25. The timestamps are local as recorded.

Within each six-frame window, the increment uses the wrapped phase change between the middle two frames. The second method averages the slopes of two overlapping five-frame fits. Each estimate uses the same midpoint as the interpolated comparator. Data age is the wait from that instant to the latest required frame, excluding device and communications delay.

The [registered protocol][protocol] rejects an ambiguous half turn and never joins windows across gaps. It uses the whole record without tuning a delay. These synchrophasors cannot replace instantaneous 10 kHz voltage samples in the [synthetic waveform study](getting-started.md). The experiment does not establish PMU compliance.

## Data credit

Markos Asprou and Lenos Hadjidemetriou, [*Real data from PMUs*][source], Zenodo, version 1, 2023, [CC BY 4.0][license]. We derived the aggregate differences above from PMU1. The [source note][note] records the filename and checksums. Recordings remain on the researcher's machine.

[source]: https://doi.org/10.5281/zenodo.8343635
[license]: https://creativecommons.org/licenses/by/4.0/
[note]: https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/main/docs/next/validation/pmu-source.md
[protocol]: https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/f85ca91/docs/next/V0.3.0.md

## Planning a future independent campaign

The [PMU campaign intake and independence protocol](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/0d6a3020415b7560d3a526d35302104017b3ec7c/docs/next/PMU376.md) records what a future paired reference study would need before selecting records. Participation by candidate institutions remains unconfirmed.
