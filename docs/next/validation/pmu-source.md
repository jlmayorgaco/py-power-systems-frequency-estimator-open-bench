# Field PMU record source

## Source and license

Markos Asprou and Lenos Hadjidemetriou, *Real data from PMUs*, version 1,
Zenodo, 14 September 2023, [DOI 10.5281/zenodo.8343635](https://doi.org/10.5281/zenodo.8343635).
The [Zenodo record](https://zenodo.org/records/8343635) describes measurements
from two PMUs installed in different substations of a real system. Its metadata
specifies [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Retain this
attribution and identify any changes when sharing derived data. The raw file
is downloaded on request into the ignored `artifacts/` directory.

The pinned file is `PMU1 data_25102022.csv`, 7,741,355 bytes. Zenodo lists MD5
`6001c602f616ae5f34fa562c264a14c3`. The downloaded bytes have SHA-256
`66ee6e3003d4bc5376048bf7866975327e477d3fc7e5f1616810613928629777`.
The acquisition script checks the size and both hashes. It uses only the
Python standard library and does not parse measurements.

## Download and verify

From the repository root, explicitly request the download with Python 3.10+

```sh
python scripts/fetch_pmu_record.py --download
python scripts/fetch_pmu_record.py --verify
```

Use `--output PATH` to select another location. An existing file is verified
and preserved. A changed file fails verification. Network access is required
only for the download. The command prints a JSON summary and never prints raw
measurements. Verify the file before passing it to the separate
[field PMU reader](../../../src/openfreqbench/io/field_pmu.py).

## Reading contract

Inspection of the downloaded file found 27 columns and 30,001 rows. The voltage
and current headings occur twice, so use
column positions rather than a dictionary keyed by the duplicate names. The
field reader selects the first group of phase A voltage magnitude and angle at
zero-based positions 1 and 2 and `Frequency` at position 25. `Dfrequency` is
at position 26. The record has 30,001 rows from 21:25:00 to 21:35:00 on 25 October
2022. All observed intervals are 20 ms, giving 50 reports per second.

Timestamps have the form `DD/MM/YYYY HH:MM:SS.mmm` and are returned without a
timezone because the file does not declare one. Voltage magnitudes retain the source units. The reader validates
`Dfrequency` but excludes it from the comparison. Angle values span approximately
−180 to 180 and are interpreted as degrees by the reader. The header does not
explicitly state units, the identity of the repeated channel groups or a
timezone. Treat the frequency column as a PMU measurement in Hz and disclose
these assumptions in any analysis.

This is a synchrophasor reporting stream, not a point-on-wave voltage capture.
It cannot establish sample-level waveform estimator accuracy at 10 kHz.
The reported frequency is itself a measurement and is not independent ground
truth. Comparisons against it measure agreement, subject to the PMU's timing,
filtering and measurement uncertainty.
