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
