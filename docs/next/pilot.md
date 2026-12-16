# Comparative 6×8 pilot

`examples/pilot_6x8.yaml` is protocol version 1. It expands to 48 candidate
method/family pairs: six local implementations and eight independently declared
signal families. The recipe records the version/provenance ticket for each
method, reference, score and coverage window, and expectation before execution.

The selected methods are ZeroCrossing (local Q1), EKF_Freq, IpDFT, TFT, RLS,
and SOGI_PLL. The package version is recorded as `0.2.0.dev0`; the referenced
validation ticket is the method evidence version. No method identifier is
substituted across implementations: in particular, local ZeroCrossing is not
P03's ZCD, and SOGI_PLL is distinct from SOGI_FLL and SRF_PLL.

Only supported combinations are executable. The matrix excludes all methods
from frequency-ramp, magnitude-step, harmonic, and interharmonic families because
the current validation set does not cover those capabilities. It permits SOGI_PLL
on the phase-jump case, ZeroCrossing on the declared AWGN case, and the methods
whose tickets establish stationary/step behavior on those families. IpDFT's
stationary-sine result is marked temporal-support-only: its ticket validates
availability and causality, not an accuracy claim. The other exclusions remain
explicit rows with a reason and ticket provenance in the output.

Every included run uses the same time, voltage, and frequency-reference arrays
for each family/seed pair. A SHA-256 identity is recorded and the command fails
if paired methods encounter different signal identities. The listed seeds are
the complete replicates. Seeds and `noise_sigma=0.01 pu` are explicit for AWGN;
harmonic orders and THD and interharmonic frequencies/amplitudes are explicit
even though those unsupported families are currently excluded.

## Windows and reporting

All families with no persistent event have an explicit stationary scoring
window. Step, ramp, magnitude, and phase families also declare their event time
and window. The runner reports RMSE, bias, and coverage on the declared score
and coverage windows. Each seed remains a separate record; it does not average
away missing outputs. Excluded and failed candidates retain their reason and
validation provenance in the JSON report.

## CLI

The `pilot` Typer subcommand is exposed as `ofb pilot plan` and `ofb pilot run`.
The packaged recipe freezes the NEXT-048 RLS parameters at decimation 10, forgetting factor 0.99 and smoothing length 20. Changing the default decimation to 50 would evaluate a different configuration. Each seed records the merged effective parameters, the recipe digest and coverage eligibility. An early scoring interval can contain estimator transients even when the availability mask is valid.

```powershell
ofb pilot plan examples/pilot_6x8.yaml
ofb pilot run examples/pilot_6x8.yaml --output artifacts/pilot_6x8.json
ofb pilot run --exploratory -o artifacts/pilot_exploratory.json
ofb pilot report artifacts/pilot_6x8.json artifacts/pilot_exploratory.json -o artifacts/pilot-review
```

The exploratory run measures all 48 candidates with the same three seeds. Every row has `included=false` and excluded cases retain the original reason. The output supports diagnosis only. Do not pool those rows with the predeclared comparison.

The first command validates the recipe and displays eligible/excluded counts.
The second writes per-seed metrics and a signal identity, keeping excluded
combinations in the report with their reasons. This pilot is a scoped diagnostic,
not a general performance guarantee or a certification claim.
