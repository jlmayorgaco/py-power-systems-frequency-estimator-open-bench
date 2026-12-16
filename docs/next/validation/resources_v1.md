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
