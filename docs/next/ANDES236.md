# ANDES dynamic trajectories · #236

The installed ANDES 2.0.0 package provides ieee39/ieee39_full.xlsx, a 39-bus dynamic case. Its SHA-256 in the tested installation is 9c2048dc94201ee48ffe816de65d53831fa1f4b0e7fdf32f24c50f1017edcfe5. ANDES is GPL-3.0-or-later. The workbook is read from the installed distribution and is not redistributed here. The upstream [release notes](https://docs.andes.app/en/v1.10.0_a/reference/release-notes.html) identify the contributed dynamic case. The package license does not establish separate rights for every underlying source, so review upstream data terms before redistributing derived datasets.

Run in an environment with ANDES 2.0.0 and this project installed. Set BLAS threads to one. Use new output directories.

```sh
python -m pip install andes==2.0.0 openpyxl
python -m scripts.andes236 --output artifacts/andes236-cleared
python -m scripts.andes236 --step 0.00390625 --output artifacts/andes236-refined
python -m scripts.andes236 --output artifacts/andes236-cleared --compare artifacts/andes236-refined
python -m pytest tests/test_andes236.py
docker build -f docker/andes236.Dockerfile -t ofb-andes236 .
docker run --rm --network none -v "$PWD/artifacts:/out" ofb-andes236 --output /out/andes236-docker
```

The bundled scheduled toggle is disabled. Each run solves power flow and initializes TDS independently. Implicit trapezoidal integration uses 1/128 s fixed steps, with event insertion, and 1/256 s for refinement. The load step increases PQ_1 active constant power by 10% at 1.4 s. The trip toggles GENROU_1 at 1.2 s. The finite-impedance fault at bus 16 starts at 1 s and clears at 1.125 s with xf=0.1. A near-solid fault with xf=0.001 failed numerical convergence at 1 s; no fallback is used.

Raw CSV retains solver times. NPZ stores bus 16 positive-sequence RMS magnitude and angle as a complex phasor on the uniform output grid, with linear magnitude and angle interpolation. The angle is in radians in the ANDES synchronous reference frame, relative to the power-flow reference. It is not an instantaneous waveform. GENROU_2 speed is exported separately in pu on its 60 Hz base. The importer receives speed times 60 as a machine-speed proxy with no voltage samples. It cannot establish bus-frequency truth. No bus-frequency estimator is supplied. Reconstructing a sinusoid from these phasors would create reconstructed data.

All four runs converged and initialized in the tested environment. The control showed zero stored voltage, angle and speed drift. ANDES warned about GENROU parameter bounds and corrected an ACEc bias. The initial bus 16 magnitude was 1.046966 pu. The independently published [MATPOWER case39](https://raw.githubusercontent.com/MATPOWER/matpower/master/data/case39.m) has 1.0325203 pu at bus 16 and angle −10.033348 degrees. ANDES gives −0.2283943 rad. These operating points differ, so this comparison does not establish equivalence. MATPOWER documents its case modifications.

Maximum coarse versus refined absolute differences for voltage, angle and speed respectively were approximately 2.1e-6 pu, 4.6e-6 rad, 2.4e-8 pu for load, 1.8e-5 pu, 3.6e-5 rad, 1.8e-7 pu for trip, and 1.5e-4 pu, 4.6e-5 rad, 1.3e-7 pu for fault. Comparison interpolates the refined series onto the coarse solver clock. Event discontinuities and output-grid interpolation limit this check. It is a trajectory check, not an estimator accuracy result. No conformance claim is made.
