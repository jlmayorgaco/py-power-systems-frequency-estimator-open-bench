# Estimator lifecycle

Configure the method once per trial. Reset all mutable state before consuming a trace. Each `update(voltage, timestamp)` returns an estimate with a validity flag. Hold invalid startup samples out of the score. Do not give a method access to the evaluation reference, events or future samples.

```text
Scenario ── time and voltage ──► runner ──► estimator.update
   │                                           │
   └── reference ───────────► metrics ◄── estimate and mask
                                 │
                          window report
```

This control exercises the registered scalar interface. It verifies that reset restores the initial state.

```python
import numpy as np
from openfreqbench.runners.paired import registered_method

times = np.arange(2000) / 10000
voltage = np.sin(2 * np.pi * 60 * times)
estimator = registered_method("ZeroCrossing").create(10000.0, 60.0)

def evaluate():
    estimator.reset()
    return [estimator.update(float(v), float(t)) for v, t in zip(voltage, times)]

a, b = evaluate(), evaluate()
assert any(item.valid for item in a)
assert [item.valid for item in a] == [item.valid for item in b]
assert [item.frequency_hz for item in a if item.valid] == [
    item.frequency_hz for item in b if item.valid
]
```

For a custom method, use `examples/my_estimator.py` or the [CSV exchange](scenarios.md). A block ending at sample `i` becomes available no earlier than that sample. A centered estimate may describe an earlier instant. Report the represented midpoint, the time of availability and the observed delivery separately. Total delay in seconds is `t_delivery - t_sim_mid`. Keep missing delivery times unclassified. A CPU duration alone cannot establish the delivery time.


## Windowed frequency controls

Use `EstimatorBase` for fixed-length frames. Create estimator state before
`configure` returns. Implement `estimate` and override `reset` if state spans
windows. Call `update` for frame validation or `profile_frame` to capture
wall and CPU times outside the algorithm. The timestamp is the window
midpoint in seconds. The first output sample is frequency in Hz. For these
symmetric windows algorithmic latency is `(N - 1) / (2 fs)` seconds.

```python
import numpy as np
from openfreqbench.core.pmu_frames import PMU_Input
from openfreqbench.estimators.base import profile_frame
from openfreqbench.estimators.frame_spectral import FFTPeakEstimator, GoertzelEstimator

times = np.arange(1000) / 10000
signal = PMU_Input(float(times[-1] / 2), tuple(np.sin(2 * np.pi * 60 * times)))
for control in (FFTPeakEstimator(), GoertzelEstimator()):
    control.configure(fs_hz=10000, window_size=len(times), nominal_hz=60)
    measured = profile_frame(control, signal)
    assert abs(measured.output.samples[0] - 60) < 0.001
    assert measured.output.t_delivery is None
```

[Method identities, latency and validation evidence](baseline-evidence.md) cover the diagnostic pilot. Apply [resource limits](fairness.md) separately from [frequency error metrics](../reports.md).

Both controls assume a resolvable tone near nominal frequency. The bound above
describes this noise-free example. Keep frame-based controls separate from
the six-method pilot. See [simulated delivery and queues](clock.md).


## Reproduce the short noise check

Run `python scripts/profile_estimators.py --output artifacts/frame-smoke`.
Both frame controls receive the same step and ramp at 30, 20 and 10 dB SNR.
`profile.csv` records absolute frequency error and reporting-interval slope
error at p95, algorithmic latency, and observed CPU and wall time. A slope
over a finite interval straddling a step is different from instantaneous
RoCoF at the discontinuity. `summary.json` hashes reproducible quantities.
The five-second CI limit applies to the study and file export after imports.
No timings from this experiment are a universal hardware guarantee.
