# IEEE 13-node regulator step

Start with `python -m pip install -e ".[opendss]"`. From a source checkout, run
`python scripts/ieee13_case.py --output artifacts/regulator` in a new directory.

The script downloads five files including the upstream license from
[DSS-Extensions test circuits](https://github.com/dss-extensions/electricdss-tst/tree/3b208397160213cae4a9e2d0a7d1aa3528ce26e1/Version8/Distrib/IEEETestCases/13Bus).
The revision and each SHA-256 digest are pinned in
`assets/opendss/ieee13/case.json`. The fetched files remain local, together
with their license and attributions. The repository fixture contains
OpenFreqBench configuration and solved values only.

## Solved observations

With DSS-Python 0.15.7, two independent power-flow solutions for Reg1
(winding 2, controls off) produced the following bus 671 observations.
The script checks every phase and the actual applied tap before accepting
the run. Inspect `snapshots.csv` and `tap_states.csv`.

| Quantity | Before | After |
| --- | ---: | ---: |
| Applied tap | 1.000 | 1.025 |
| Phase 1 voltage, pu RMS | 0.925508 | 0.949283 |
| Phase 1 angle, degrees | −5.599228 | −5.587494 |

For an electromagnetic transient on a single line, run the [coupled circuit experiment](../protocols.md#coupled-line-transient).

## Synthetic replay

`synthetic_replay.csv` joins two 60 Hz sinusoids at an assigned event
time of 0.5 seconds with 10 kHz sampling. The two voltage magnitudes and
phase offsets come from the solved power flows. Frequency and RoCoF are
undefined at the switch. The replay can exercise response to a phasor
step. The simulation provides no dynamic frequency response, regulator
timing measurement or physical RoCoF reference.

For a trusted local master file use `run_ieee13_regtap` from
`openfreqbench.scenarios.opendss`. The master file and any redirects must
be reviewed before execution. Set `OFB_IEEE13_MASTER`, `OFB_IEEE13_REGULATOR`
and `OFB_IEEE13_BUS` to run the optional live feeder test.
