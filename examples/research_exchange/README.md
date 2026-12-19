# Local CSV exchange example

This is a checkout-only example. Run commands from the repository root.

This example runs a trusted local executable in a separate process for each
prediction. It uses the existing OpenFreqBench offline Python entry point.
The generated bridge is private because it contains absolute local paths.
Review the executable and algorithm before generating or running it. There
is no sandbox. Programs retain your account's filesystem and network access.
Do not submit untrusted code or use a public execution service.

## Run locally

From the repository root in PowerShell, choose a new private directory outside
the repository. The generator refuses to overwrite a file.

~~~powershell
$private = Join-Path $env:TEMP "ofb-exchange-private"
New-Item -ItemType Directory -Path $private
$python = (Get-Command python).Source
python examples/research_exchange/make_bridge.py --kind python --executable $python --algorithm examples/research_exchange/control.py --output (Join-Path $private "python_bridge.py")
ofb benchmark (Join-Path $private "python_bridge.py") --trials 1 -o (Join-Path $private "python_results")
~~~

For Julia, resolve the actual executable, particularly when Windows exposes an
application execution alias, and generate a second bridge.

~~~powershell
$julia = julia --startup-file=no -e 'print(joinpath(Sys.BINDIR, Base.julia_exename()))'
python examples/research_exchange/make_bridge.py --kind julia --executable $julia --algorithm examples/research_exchange/control.jl --output (Join-Path $private "julia_bridge.py")
ofb benchmark (Join-Path $private "julia_bridge.py") --trials 1 -o (Join-Path $private "julia_results")
~~~
Use a new output directory for each benchmark. For a native executable use
`--kind native --executable <file>` and omit `--algorithm`. The executable
must accept input and output filenames as its two arguments. The generator
pins the executable and, where applicable, the algorithm file by SHA-256.
The bridge source hash identifies this configuration to the benchmark.
Changing either pinned file fails the prediction. Dependencies and the
runtime behind a launcher are outside the hash boundary. Review and pin
those separately for laboratory use. The default timeout is 30 seconds and
can be set with `--timeout`.

## Exchange v1

UTF-8 CSV with a header, decimal numbers and no extra columns. Input columns
are `time_s,voltage_pu`. Time is seconds since the first sample, starting at
zero on a uniform grid. Voltage is the observed phase-A per-unit value.
Only observations are passed. The process receives the entire record, so
OpenFreqBench classifies this bridge as offline even if an algorithm uses
only past samples. The first output record must be
`ofb-exchange-v1,<sha256>` where the lowercase hexadecimal SHA-256 covers
the exact input file bytes, including its line endings. The next record
is the header. Output columns are `time_s,frequency_hz,valid`. Return
exactly one row per input in the same order, with the identical numeric
timestamp. A valid row has a finite Hz value and flag 1, including a zero
frequency if genuinely estimated. An invalid row has an empty frequency
and flag 0. No timestamp shifts, held values for missing rows, or reference
frequency are supplied by the bridge.

Time denotes the physical sample instant. The example holds the most recent
completed rising-crossing period estimate until another crossing arrives.
It uses linear interpolation and emits no estimate until two crossings.
Both controls deliberately invalidate every 97th zero-based frame.
The data age of a held estimate grows since its last crossing. No emission
timestamp or measured latency is encoded. Device clocks and streaming
interfaces need separate conventions and validation.

`run` returns values and a ledger of rejected frame indices and reasons.
The SDK entry point converts rejected frames to NaN for benchmark scoring.
A mismatched version or input hash rejects stale output even when timestamps
match. Malformed rows, missing rows, changed files, nonzero exits and timeouts fail
the invocation. Temporary files are removed on normal completion and on
exceptions. The example does not persist the frame ledger in benchmark
reports. The benchmark retains its own validity and failure evidence.
Local temporary files, generated bridges and benchmark results may contain
sensitive information. Review before sharing. No network service is used.

## Checks and exchange between labs

Run `python -m pytest tests/integration/test_research_exchange.py -q`.
The Julia comparison skips when Julia is unavailable. The test uses a
synthetic frequency ramp with voltage offset and the fixed
`G5_E20_SNR_Sweep` realization at seed 41000. It compares dropped frames,
RMSE and hashes of predictions rounded to six decimal Hz. Both controls
are original example code in this repository. Share only material you have
rights to share. For a lab round trip, exchange reviewed algorithm sources,
their hashes, the protocol and an agreed synthetic input under suitable
rights. Each lab generates its own private bridge, records runtime versions
and hashes, and compares the frame ledger and canonical prediction hashes.
The generated bridges can have different source hashes because local paths
and runtimes differ. This example does not establish device accuracy,
metrological traceability or support for specific hardware.

Numeric fields use ASCII decimal notation with an optional sign and exponent.
Timestamps must increase strictly. The bridge checks that the input bytes remain
unchanged during execution.
