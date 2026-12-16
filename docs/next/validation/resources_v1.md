# Resource and machine comparisons for 0.2

## Baseline resource profile · issue 94

The [default resource suite](../../../examples/suites/resource_v1.yaml)
defines a **local software replay** at five reports per second. Its
limits apply only to this suite. Omitted limits in other suites remain
disabled. This is an engineering target for the Python reference
implementation, separate from the accuracy pilot and PMU conformance.

Use the twelve controls from `scripts/evaluate_stability.py`, one fresh
process per method, the same 24 nonoverlapping frames per process and
one thread for each numerical library. Each frame has 2,000 samples
at 10 kHz with nominal 60 Hz and 20 dB of additive Gaussian noise.
Start each frame with fresh estimator state to enforce finite input
support. Count the full 200 ms record as the support bound. Release
the complete frame on a monotonic replay schedule. Record actual output
availability on the same clock, including reset, processing and backlog.
Represented time comes from the output when available. Use the frame
center for centered spectral estimates and the last sample time for
causal sample reports that target the current sample. Record this
convention with each observation. Do not estimate elapsed time from
aggregate throughput.

The 300 ms p95 delivery budget allows half a frame to receive a centered
estimate's final sample plus one report period to deliver it. The memory
budget allocates 256 decimal MB per isolated process, including interpreter
and loaded dependencies, targeting four processes per 1,024 MB.
Use the OS process high-water mark. Disclose cold start separately
from steady process operation. Retain every delivery, signal digest,
support and validity. All 12 methods must produce 24 finite valid outputs
and meet all limits through `evaluate_fairness`. A missing method, dropped
report, missing metric or exceeded limit is a failure. Report failed
measurements and never select just the fastest repetition.

### Acquisition-aware adapter, specified after the cold-frame preflight

A cold SRF PLL reports an invalid phase until its declared two-cycle
acquisition completes. A phase fit over all 2,000 cold-start outputs
therefore includes invalid observations. Preserve this configuration and
its failures. Run a second, separately labelled configuration under the
same budget and input schedule. Pass the first `structural_latency_samples()`
samples after each reset directly through the unmodified SRF PLL. At
10 kHz and 60 Hz this is 333 samples. Fit phase on the remaining 1,667
outputs of that same instance, with the represented instant at the center
of the fit. Any invalid phase in that fit still invalidates the report.
Count all 2,000 samples, the acquisition time and memory in the resource
gate. Record the variant and acquisition count. All 24 independent frames
must still produce a valid report. Repeat all other methods unchanged.
Passing this profile cannot validate the original cold-frame fit.

### Measured delivery on the Windows reference workstation

The initial run failed with 0/24 valid SRF PLL frames. The acquisition-aware
variant passed all 288 reports on the same waveform. Both runs used
SHA-256 `adf68ae3275987a3f325bb566993670c600d9b4c18877106f7218169f7cc4939`.
The counts below are per method. Latency and RSS refer to the acquired
run. The maximum resident memory includes the Python interpreter.

| Estimator | Cold fit valid | Acquired run valid | p95 ms | Peak MB |
| --- | ---: | ---: | ---: | ---: |
| ZeroCrossing | 24 | 24 | 3.987 | 154.427 |
| EKF_Freq | 24 | 24 | 68.720 | 154.194 |
| IpDFT | 24 | 24 | 2.839 | 154.501 |
| TFT | 24 | 24 | 17.078 | 154.812 |
| RLS | 24 | 24 | 18.139 | 154.501 |
| SOGI_PLL | 24 | 24 | 15.789 | 154.730 |
| FFTPeakEstimator | 24 | 24 | 102.199 | 156.025 |
| GoertzelEstimator | 24 | 24 | 101.497 | 154.845 |
| SRF_PLL.phase | 0 | 24 | 109.365 | 155.116 |
| IpDFT.frame | 24 | 24 | 128.215 | 155.116 |
| TaylorFourier.frame | 24 | 24 | 132.527 | 155.333 |
| KalmanPhasor.frame | 24 | 24 | 109.820 | 153.502 |

In the first SRF frame the represented instant moved from 0.09995 s to
0.1166 s. The observation still spanned all 2,000 samples. The validity
and resource checks say nothing about frequency accuracy. Keep the
per-frame data for inspection. Process startup is reported separately.

```sh
python -m scripts.fairness_trial --output artifacts/cold
# Expected nonzero exit for the full cold phase fit.
python -m scripts.fairness_trial --pll-acquisition --output artifacts/acquired
ofb fairness --suite examples/suites/resource_v1.yaml --summary artifacts/acquired/summary.csv --report-compliance
```

## Cross-machine calibration · issue 139

Preserve the existing MHz comparison, raw wall times and its failed
historical trials. For a separate workload-specific correction, use a
fixed synthetic stationary noisy sinusoid calibration independent of
the 24 paired IBR records. Measure the same two estimator implementations
on both virtual machines with a single worker. Keep calibration and test
seeds disjoint. Alternate calibration and measurement order to limit
clock drift. Use the same number of samples and the same execution path
per method. The calibration obtains a throughput score in samples per
second for each method, without using the IBR timings. The corrected
source time is the measured IBR time multiplied by source calibration
throughput divided by reference calibration throughput.

Compare mean corrected execution time to reference mean execution time.
Both methods must be within ±10% on two separate runners, with complete
matching workload descriptions. Keep the uncorrected time and the clock
correction alongside it. No exclusion of slow samples, changes to
tolerance, or selection of the fastest runner. The profile applies to
these implementations and execution conditions only. It cannot measure
a code regression when the code used for calibration also changes.
The same-host regression comparison stays independent.

### Independent two-runner trial

[Run 49729622985](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/actions/runs/49729622985/job/153192833320)
measured two isolated Ubuntu VMs using one Python worker and one numerical
thread per library. All 24 pairs of noise seeds matched between machines.
The 24 calibration seeds were disjoint from the 24 IBR seeds. The table
compares source time to reference time. Negative values mean faster source.

| Method | Raw | Clock corrected | Throughput corrected |
| --- | ---: | ---: | ---: |
| EKF_Freq | −0.0233% | +18.2882% | −0.0964% |
| ZeroCrossing | +2.2502% | +20.9780% | +0.9421% |

Both raw differences were already within the target on this pair. Clock
correction made the comparison worse. The separate throughput correction
met the target. This is evidence for these runners, not an estimate of
universal portability. The raw profiles remain available in the
`normalized-vm-study` artifact during its retention period. [Archived inputs and observations](records/README.md)
are also available in this repository.

A [second validation](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/actions/runs/49730611476/job/153195989258)
had raw differences of −25.27% for EKF and −26.53% for zero crossing.
The clock correction gave −47.21% and −48.10%. Independent calibration
gave −0.62% and −1.59%. The [Linux resource job](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/actions/runs/49730611476/job/153195576572)
returned 288 valid reports across 12 methods. The largest p95 was
127.50 ms and the largest process peak was 169.17 MB.

On a [third VM pair](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/actions/runs/49731557615/job/153199123709)
EKF and zero crossing took 48.63% and 21.93% longer on the source host.
Clock correction left gaps of 40.71% and 15.43%. Throughput correction
reduced the differences to 1.20% and 1.30% for this workload.
