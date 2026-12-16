# Synthetic truth consistency validation

`openfreqbench.scenarios.validation.validate_truth` compares analytic phase,
frequency, and RoCoF on a regular sample grid. For each interval it compares
the phase increment divided by `2π Δt` with the interval-average frequency,
and the frequency difference divided by `Δt` with the interval-average
RoCoF. This midpoint rule is exact for a linear frequency ramp and makes units
explicit.

By default one interval at each trace edge is excluded. Intervals adjacent to
`step_event` samples are excluded because an ideal frequency step has an
impulse derivative, not finite RoCoF. Intervals spanning a finite RoCoF change
are also excluded; NaN/nonfinite references are preserved as unavailable.
`edge_samples` controls the extra edge interval budget. The report contains
per-metric maximum absolute delta, RMSE delta, tolerance, checked count, and
excluded count, plus explanatory messages on failure.

The validator checks internal consistency of supplied truth arrays. It does
not estimate frequency from voltage, certify a model of a measured waveform,
or prove that the truth is physically correct. Distortion, noise, amplitude
events, and measurement uncertainty require separate validation; a passing
truth check is not a performance or compliance result.
