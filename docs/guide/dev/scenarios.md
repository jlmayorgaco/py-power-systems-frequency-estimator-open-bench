# Scenarios and CSV exchange

## Generate a controlled ramp

Choose the nominal frequency, sample rate, event, ramp duration and slope before evaluating methods. Verify phase and reference frequency inside each continuous segment. Record the generator version and seed.

```python
import numpy as np
from openfreqbench.scenarios.g1.dynamic_catalog_v1 import G1_DynamicCatalogV1

case = G1_DynamicCatalogV1(mode="ramp", seed=7, ramp_rate_hz_s=2.0)
state = case.build().state
inside = (state.t > 0.51) & (state.t < 1.49)
expected = 60 + 2 * (state.t[inside] - 0.5)
np.testing.assert_allclose(state.f_true[inside], expected)
```

## Load a local capture

Start with a headered CSV. Time is in seconds. Declare the measured channel and its physical voltage base. A missing reference permits relative comparisons only.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from openfreqbench.adapters.playback import load_csv_capture

with TemporaryDirectory() as folder:
    path = Path(folder) / "input.csv"
    path.write_text("t,v\n0,0\n0.0001,2\n0.0002,4\n", encoding="utf8")
    case = load_csv_capture(path, time_column="t", voltage_column="v", base_voltage_v=100.0)
    assert abs(case.fs_hz - 10000) < 1e-6
    assert case.reference_hz is None
    assert not case.can_publish
```

## Exchange predictions

Run `ofb study inputs artifacts/demo -o artifacts/inputs`. Process each file independently. Return one file per seed with columns `signal_sha256,t_s,frequency_hz,valid`. Preserve each timestamp and signal hash. Then run `ofb study compare artifacts/demo --predictions predictions --method Candidate-v1 -o artifacts/comparison`.

If a sampling rate differs, check seconds versus milliseconds and remove duplicated timestamps at the source. Never slide the output in time to minimize the test error. Missing or NaN truth cannot support an absolute score. Mark invalid startup samples explicitly. Keep recordings local unless their owner authorizes a separate distribution.


## Stream a mapped measurement file

Use `CSVScenario(path, map={"time": "t", "signal": "Va"}, fs_hz=10000)`
from `openfreqbench.scenarios.adapters.csv_scenario`. The required fields
are seconds and measured voltage. Optional `f_true` (Hz) and `rocof_true`
(Hz/s) map to separate reference columns. Pass only the measured voltage
and time to your estimator. Missing references stay `None`.

Each iteration uses a fresh UTF-8 file and reads records on demand.
Malformed numeric fields, repeated or descending timestamps and sample grid
disagreements include the path and line number. Omit `fs_hz` for irregular
timestamps. Process records as they arrive to keep memory bounded.
