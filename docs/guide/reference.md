# Compare phase estimates with a separate frequency record

Use `ofb reference` with two local CSV files that share a clock and an origin.
Only the voltage phase, nominal frequency and reporting rate enter the two
estimators. The scorer uses the second record to evaluate both predictions at
the same physical instant. For a frequency channel from the **same PMU**, use
the [0.3.0 field comparison](field-pmu.md) instead.

## Run the signed offset control

From the root of a source checkout with OpenFreqBench installed, run this
synthetic example. The command prints aggregate JSON. Add `-o comparison.json`
to create a new file. Existing files are protected.

```sh
ofb reference examples/reference/phase.csv examples/reference/frequency.csv --nominal-hz 50 --report-rate-hz 50 --reference-rate-hz 50 --kind simulated --phase-source linear-phase --reference-source offset-control --time-base shared-trigger --uncertainty-mhz 0
```

The trigger defines time zero in both files. The phase series begins there.
The frequency series begins 40 ms later. The example uses these exact rows.

**Voltage phase**

```csv
time_ns,angle_deg
0,0
20000000,0.9
40000000,1.8
60000000,2.7
80000000,3.6
100000000,4.5
```

**Independent programmed frequency**

```csv
time_ns,frequency_hz
40000000,50.135
60000000,50.135
```

There is one common midpoint, at 50 ms. The phase advances 0.9° in 20 ms,
giving `50 + 0.9 / (360 × 0.020) = 50.125 Hz`. Every increment is equal,
so the five-frame fits give the same result. Linear interpolation of the
programmed frequency gives 50.135 Hz. The signed difference is
`1000 × (50.125 − 50.135) = −10 mHz`.

| Method | Count | Data age | Bias | Mean absolute | RMS | Absolute P95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Increment | 1 | 10 ms | −10 mHz | 10 mHz | 10 mHz | 10 mHz |
| Five-frame slope | 1 | 50 ms | −10 mHz | 10 mHz | 10 mHz | 10 mHz |

In a copy of the second CSV, replace both values with 50.115 Hz. The bias
becomes **+10 mHz**. The input reference hash changes and the estimate hash
stays fixed. To test rejection, change only the second timestamp to 80000000.
The missing 60 ms sample leaves no pair of adjacent reports bracketing 50 ms.
The command fails without creating a result.

## Prepare a recording

Use comma-separated UTF-8 files with the exact two-column headers above.
Write times in increasing order. Keep the original separation between start
times when converting both streams to nonnegative integer nanoseconds.
Resetting each file to its own first row could pair unrelated observations.

| Input | Meaning |
| --- | --- |
| `angle_deg` | Finite voltage phasor angle from −180° to +180° relative to the nominal rotation. Positive rotation increases estimated frequency. Supply at least six consecutive frames. |
| `frequency_hz` | Finite positive absolute frequency at the recorded instant. Supply at least two samples. |
| `--nominal-hz` | Rotation frequency of 50 or 60 Hz. |
| `--report-rate-hz`, `--reference-rate-hz` | Respective positive integer rates in samples per second. The rates may differ from each other and from nominal. |
| `--phase-source`, `--reference-source` | Distinct public IDs for the voltage and frequency sources. Keep the mapping to provenance in the experiment record. |
| `--time-base` | Public ID for the shared clock and epoch. Retain evidence of synchronization and any timestamp corrections. |

Each stream's first timestamp anchors its uniform grid. For grid index
`i` and rate `R`, use `first_ns + round(i × 1000000000 / R)`. Round each
elapsed time separately. At 60 reports/s the first offsets are 0, 16666667,
33333333 and 50000000 ns. The maximum rounding allowance is half a nanosecond.
The scorer uses the exact grid periods. Duplicate, reordered and off-grid
timestamps stop the run. Preserve gaps as missing rows.

IDs are 1–128 characters, begin with an ASCII letter or digit and may also
contain `_`, `.`, `:`, `+` or `-`. IDs go into the JSON. Avoid private
identifiers. The command rejects matching source IDs regardless of case,
aliases of one file, identical file contents and identical time/value pairs
across the full records. No software check can establish independence from
the contents alone.

## Declare the scope and uncertainty

`--uncertainty-mhz` records the declared standard uncertainty of the frequency
reference in mHz. It does not adjust the scores or supply a confidence
interval. Choose the record kind that matches the evidence.

| `--kind` | Uncertainty | Interpretation |
| --- | --- | --- |
| `simulated` | Required, finite and nonnegative | Synthetic control. Zero describes an exact model value in this example. |
| `setpoint` | Finite and positive when known. Omit for JSON `null`. | Comparison against a physical source's programmed frequency. A setpoint can differ from the delivered signal. |
| `laboratory` | Required, finite and positive | Declared laboratory comparison. Retain instrument identity, calibration history, measurement conditions and an uncertainty budget separately. |
| `field` | Finite and positive when known. Omit for JSON `null`. | Agreement between instruments. Location, filtering and timing can all contribute to the difference. An accuracy claim would require additional evidence. |

The output confers no calibration, traceability or compliance.

## Read the aggregate

The `ofb-reference-v1` JSON includes declarations, SHA-256 hashes of both
input files, counts and `methods.increment` and `methods.slope5`. Within
each six-frame window, the increment uses the two central phases. The
second method averages the slopes of the two overlapping five-frame
least-squares fits. The [phase lab](lab.md) illustrates this construction.
Each change in angle must be physically smaller than half a turn. Exact
half-turns are ambiguous and rejected. Larger changes can alias.

Both estimates represent the midpoint of the central pair. Their newest
inputs arrive 0.5 and 2.5 reporting periods later, respectively.
`measurement_age_ms` excludes device, processing and communication delays.
The scorer accepts an exact reference sample or linearly interpolates two
adjacent samples. It never extrapolates or searches for an optimal lag.

The number of possible midpoints is `frames + missing_frames − 1`. To
account for all of them, sum these disjoint counts.

- `boundary_midpoints` counts four edge positions without a full window.
- `phase_gap_excluded_midpoints` counts interior windows missing phase data.
- `outside_reference_midpoints` counts remaining positions beyond the reference span.
- `reference_gap_excluded_midpoints` counts remaining positions without local reference support.
- `pairs` counts scored instants, including `interpolated_pairs`. Zero pairs stop the run.

The scores use 1000 times the estimate minus reference difference in Hz.
`bias_mhz` is the signed mean. `mae_mhz` averages absolute differences.
`rms_mhz` is the root mean square and `p95_abs_mhz` is the linearly
interpolated 95th percentile of absolute differences. Overlapping windows
make `count` unsuitable as an independent sample size. The
`estimates_sha256` digest covers all consecutive phase windows before
reference exclusions, in order, with each increment and slope in Hz encoded
as two big-endian binary64 values.

## Run the offline controls

Install the development dependencies in a source checkout and run the tests.

```sh
python -m pip install -e ".[dev]"
python -m pytest tests/unit/test_phase_reference.py tests/integration/test_reference_cli.py tests/unit/test_field_agreement.py tests/unit/test_field_pmu.py
```

The 50 and 60 Hz controls generate wrapped phase from
`179 + 360 × (0.25 t + r t² / 2)` degrees, with time in seconds and ramps
`r` of −2, 0 and +2 Hz/s. A separate grid evaluates
`nominal + 0.25 + r t` Hz directly. Tests require RMS below 1e−9 mHz on
these analytic records and absolute error at most 1e−9 mHz for the signed
offset example. These are numerical checks on deterministic inputs.
Measured data require their own uncertainty analysis.
