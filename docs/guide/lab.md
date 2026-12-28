# From phase to frequency

This example uses six phase reports. If the header offers **Web lab**, you can also compare two controls on voltage samples in your browser. The [local Python workflow](researcher.md) works independently of the web lab.

<link rel="stylesheet" href="../assets/lab.css">
<script src="../assets/lab.js" defer></script>

<section id="phase-lab" class="phase-lab" aria-label="Phase frequency lab">
  <div class="lab-heading">
    <p>Explore two midpoint estimates from six synthetic phase reports. The calculation runs in your browser.</p>
  </div>
  <fieldset id="lab-controls" disabled>
    <legend>Signal parameters</legend>
    <div class="lab-control">
      <label for="lab-frequency">Midpoint frequency <output id="lab-frequency-value" for="lab-frequency">50.5 Hz</output></label>
      <input id="lab-frequency" type="range" min="45" max="55" step="0.1" value="50.5">
      <div class="lab-limits" aria-hidden="true"><span>45 Hz</span><span>55 Hz</span></div>
    </div>
    <div class="lab-control">
      <label for="lab-ramp">Frequency ramp <output id="lab-ramp-value" for="lab-ramp">1.5 Hz/s</output></label>
      <input id="lab-ramp" type="range" min="-2" max="2" step="0.1" value="1.5">
      <div class="lab-limits" aria-hidden="true"><span>−2 Hz/s</span><span>2 Hz/s</span></div>
    </div>
    <label class="lab-check"><input id="lab-perturb" type="checkbox"> Add fixed phase perturbations</label>
  </fieldset>
  <p id="lab-status" class="lab-status" role="status">Interactive controls require JavaScript and WebAssembly.</p>
  <div class="lab-results" aria-live="polite" aria-atomic="true">
    <div><span>Synthetic midpoint</span><strong id="lab-reference">50.500 Hz</strong></div>
    <div><span>Increment · 10 ms age</span><strong id="lab-increment">50.500 Hz</strong></div>
    <div><span>Five-point slope · 50 ms age</span><strong id="lab-slope">50.500 Hz</strong></div>
  </div>
  <figure class="lab-figure">
    <figcaption>Unwrapped phase across six reports <span id="lab-phase-range"></span></figcaption>
    <svg viewBox="0 0 600 180" role="img" aria-label="Synthetic phase at six report times, from minus 50 to plus 50 milliseconds">
      <path class="lab-grid" d="M30 30 H570 M30 90 H570 M30 150 H570 M30 30 V150 M138 30 V150 M246 30 V150 M354 30 V150 M462 30 V150 M570 30 V150"></path>
      <polyline id="lab-phase-line" points="30,150 138,126 246,102 354,78 462,54 570,30"></polyline>
      <g id="lab-phase-points"></g>
    </svg>
    <div class="lab-limits" aria-hidden="true"><span>−50 ms</span><span>Midpoint</span><span>+50 ms</span></div>
  </figure>
</section>

## What the example measures

The synthetic phase is relative to a 50 Hz nominal carrier. Six reports are spaced 20 ms apart. The increment uses the two central reports. The slope averages two centered five-report least-squares slopes. Both estimates refer to the midpoint between the central reports. Their newest inputs arrive 10 ms and 50 ms after that midpoint, respectively. The ages exclude processing and communication time.

The optional perturbations are fixed offsets in degrees. They illustrate sensitivity to phase changes and do not model a physical PMU. The browser computes a bounded six-angle example with a fixed WebAssembly kernel. No data is uploaded or downloaded at runtime.

## Static example

At 50 Hz with zero ramp and no perturbations, all six relative phases are 0°. Both estimates are 50 Hz. This example remains available when scripting or WebAssembly is disabled.

The lab is an educational calculation. A complete study uses the CLI to generate or load evidence, evaluate methods over trials and verify the saved results. See the [paired effects guide](paired-effects.md) for comparison of saved studies.

## Build and verify

The auditable kernel is `native/phase.wat`. Compile it with WABT and embed the resulting bytes with `python scripts/build_wasm.py`. Use `python scripts/build_wasm.py --check` to compare the embedded module with a fresh compilation. On systems using the WABT Node.js package, pass `--wabt-bin` followed by the path to its `bin/wat2wasm` script. The parity tests compare the kernel against the Python phase estimator with an absolute tolerance of 1e-9 Hz.

For a voltage experiment with 16 estimators, follow the [single-block F34 guide](first-study.md).
