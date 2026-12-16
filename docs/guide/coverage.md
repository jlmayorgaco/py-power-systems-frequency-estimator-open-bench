# Estimator coverage

<link rel="stylesheet" href="../assets/coverage.css">
<script src="../assets/coverage.js" defer></script>

<!-- coverage:start -->

The [matrix run](matrix.md) covers **40 methods across 28 cases** with one trial per case (seed 40124). The CLI reports 40 observed and 1,080 scored results.

The scored methods share only **1 to 96 sample times** per case. A single trial cannot establish a ranking.

<!-- CLI manifest SHA-256 ea99467d02a576966a81f9b7b9f5d6d1714a0a196e044d18f8d4c659173d8810 -->
<a id="coverage-csv" href="../assets/coverage.csv?v=ea99467d02a5" data-cases="28" data-methods="40" download>Download all 1,120 results (CSV)</a> · [How to read the table](#reading-the-results)

<!-- coverage:end -->

<section id="coverage" aria-label="Results by case">
  <div id="coverage-controls" hidden>
    <label for="coverage-case">Case</label>
    <select id="coverage-case" aria-controls="coverage-results"></select>
  </div>
  <p id="coverage-status" role="status" aria-atomic="true">Use the CSV for all cases when the interactive table is unavailable.</p>
  <table class="coverage-table" id="coverage-results" aria-describedby="coverage-status" role="table" hidden>
    <caption id="coverage-caption"></caption>
    <thead role="rowgroup">
      <tr role="row">
        <th scope="col">Method</th>
        <th scope="col">Status</th>
        <th scope="col">Valid</th>
        <th scope="col">Individual<br>RMSE (Hz)</th>
        <th scope="col">Shared<br>RMSE (Hz)</th>
      </tr>
    </thead>
    <tbody id="coverage-rows" role="rowgroup"></tbody>
  </table>
</section>

## Reading the results

**Valid** is the percentage of input samples for which the method returned a valid frequency estimate. A method that reports once per block can cover fewer sample times than one that reports at every step.

**Individual RMSE** measures root mean square error against the analytic frequency reference wherever that method has a valid estimate. **Shared RMSE** uses only the sample times where every scored method has a valid estimate. These times can be far apart. If the methods overlap at just one sample, shared RMSE is the absolute error at that instant.

**Scored** means the case has a reference and the method produced valid estimates. **Observed** means valid estimates were available without an independent reference. The simulated Chamorro playback falls into this second group. A dash marks a missing value. An RMSE of zero means the estimates matched the reference at the evaluated sample times.

## Where the numbers come from

The table reads the same aggregate CSV you can download above. It displays methods in registry ID order and rounds errors to four significant digits. The CSV keeps the full precision of the CLI output, including sample counts for both error measures. It contains no waveforms or model weights.

See [how to reproduce the matrix](matrix.md) for the inputs and execution settings. To refresh the page from a complete single-trial run, pass its directory to `python scripts/build_coverage.py`. The script verifies the run before exporting any results. Add `--check` to compare the published summary and CSV with that run.
