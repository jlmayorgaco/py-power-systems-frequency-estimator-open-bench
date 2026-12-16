/* The download and the interactive table use the same verified aggregate CSV. */
(function () {
  "use strict";

  const percent = new Intl.NumberFormat("en-US", { style: "percent", maximumFractionDigits: 3 });
  const count = new Intl.NumberFormat("en-US");

  function readCases(csv, expectedCases, expectedMethods) {
    // build_coverage.py rejects fields that would need CSV quoting.
    const [header, ...lines] = csv.trimEnd().split(/\r?\n/);
    const columns = header.split(",");
    const cases = new Map();
    for (const line of lines) {
      const values = line.split(",");
      if (values.length !== columns.length) throw new Error("Incomplete coverage row");
      const row = Object.fromEntries(columns.map((name, i) => [name, values[i]]));
      if (!cases.has(row.scenario)) cases.set(row.scenario, []);
      cases.get(row.scenario).push(row);
    }
    if (cases.size !== expectedCases ||
        [...cases.values()].some(rows => rows.length !== expectedMethods)) {
      throw new Error("Incomplete coverage matrix");
    }
    return cases;
  }

  function errorHz(value) {
    if (value === "") return "—";
    const hz = Number(value);
    if (hz === 0) return "0";
    return hz < 0.001 ? hz.toExponential(3) : hz.toPrecision(4);
  }

  function describe(rows) {
    const first = rows[0];
    const prefix = first.scenario + " · " + rows.length + " methods. ";
    if (first.status === "case_error") return prefix + "Case failed. " + first.reason;
    const samples = count.format(first.samples);
    const signal = first.input_kind + " input, " + Number(first.nominal_hz) + " Hz nominal";
    const intro = prefix + signal[0].toUpperCase() + signal.slice(1) + ". ";
    if (first.reference_kind === "unavailable") {
      return intro + samples + " samples. No independent reference, so neither RMSE is available.";
    }
    const scored = rows.find(row => row.status === "scored");
    if (!scored) return intro + "No methods produced a score.";
    return intro + "Scored methods share " + count.format(scored.common_samples) +
      " of " + samples + " samples.";
  }

  function makeRow(row) {
    const tr = document.createElement("tr");
    tr.setAttribute("role", "row");
    tr.dataset.method = row.method;
    tr.dataset.status = row.status;
    const name = document.createElement("th");
    name.scope = "row";
    name.setAttribute("role", "rowheader");
    name.textContent = row.method;
    tr.append(name);
    const state = row.status.replace("_", " ");
    const cells = [
      ["Status", state[0].toUpperCase() + state.slice(1) + (row.reason ? " · " + row.reason : "")],
      ["Valid", row.valid_fraction === "" ? "—" : percent.format(row.valid_fraction)],
      ["Individual RMSE (Hz)", errorHz(row.rmse_hz)],
      ["Shared RMSE (Hz)", errorHz(row.common_rmse_hz)]
    ];
    for (const [label, value] of cells) {
      const td = document.createElement("td");
      td.setAttribute("role", "cell");
      td.textContent = value;
      if (label !== "Status") {
        const mobileLabel = document.createElement("span");
        mobileLabel.setAttribute("aria-hidden", "true");
        mobileLabel.textContent = label;
        td.prepend(mobileLabel);
      }
      tr.append(td);
    }
    return tr;
  }

  async function initialize() {
    const controls = document.getElementById("coverage-controls");
    if (!controls || controls.dataset.ready) return;
    controls.dataset.ready = "true";
    const file = document.getElementById("coverage-csv");
    const select = document.getElementById("coverage-case");
    const status = document.getElementById("coverage-status");
    const body = document.getElementById("coverage-rows");
    status.textContent = "Loading cases…";
    try {
      const response = await fetch(file.href);
      if (!response.ok) throw new Error("Coverage CSV unavailable");
      const cases = readCases(await response.text(), Number(file.dataset.cases), Number(file.dataset.methods));
      for (const name of cases.keys()) select.add(new Option(name, name));
      if (cases.has("IBR_Fault_v1")) select.value = "IBR_Fault_v1";
      function update() {
        const rows = cases.get(select.value);
        body.replaceChildren(...rows.map(makeRow));
        document.getElementById("coverage-caption").textContent = "Results for " + select.value;
        status.textContent = describe(rows);
      }
      select.addEventListener("change", update);
      update();
      controls.hidden = false;
      document.getElementById("coverage-results").hidden = false;
    } catch {
      status.textContent = "The table could not load. Use the CSV link above to inspect the results.";
    }
  }

  if (typeof document === "undefined") return;
  if (typeof document$ !== "undefined") document$.subscribe(initialize);
  else initialize();
}());
