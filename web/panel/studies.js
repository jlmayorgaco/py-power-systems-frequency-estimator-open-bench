/* The study controller receives summaries rather than retaining millions of samples. */
"use strict";
const build = STUDY_BUILD;
const get = (id) => document.getElementById(id);
let editor;
const registry = location.hash === "#registry";
const kind = registry ? "registry" : "panel";
const engine = build.engines[kind].sha256;
const browserStudio = !!build.studio?.browser && location.hash === "#studio";
const protocol = registry
    ? "registry-web-v1"
    : browserStudio
      ? "studio-web-v1"
      : "panel-web-v1";
document.querySelector("footer").textContent =
    "OpenFreqBench · " + protocol + " · Private until you share";
const controls = [
    "ekf",
    "esprit",
    "ipdft",
    "koopman",
    "lkf2",
    "pll",
    "prony",
    "ra_ekf",
    "rls",
    "sogi_fll",
    "sogi_pll",
    "tft",
    "tkeo",
    "type3_sogi_pll",
    "ukf",
    "zcd",
];
const labels = [
    ...[-2, 0.25, 0.5, 1, 2, 5, 10, 15, 20].map((v) => "Ramp · " + v + " Hz/s"),
    ...[-10, 1, 5, 10, 15, 25, 50].map((v) => "Magnitude · " + v + "%"),
    "Amplitude modulation",
    "Phase modulation",
    "AM and PM",
    "Phase step +20°",
    "Phase step +60°",
    "Phase step −60°",
    ...[2, 6, 12].map((v) => "Harmonics · " + v + "%"),
    ...[60, 50, 40, 30, 20].map((v) => "Ringdown · " + v + " dB"),
    "Frequency step +1 Hz",
    "Steady tone",
    "30 Hz interference",
    "Composite fault",
    "Composite fault · 30 dB",
    "Jump and ramp",
    "Sag, DC and ramp",
    "Negative jump fault",
    "Sag and ramp",
    "DC and ramp",
];
document
    .querySelectorAll(".protocols a")
    [registry ? 2 : browserStudio ? 3 : 1].setAttribute("aria-current", "page");
const cases = registry
    ? build.catalog.scenarios.filter((id) => !(id in build.catalog.unsupported))
    : labels.map((_, i) => "F" + String(i + 1).padStart(2, "0"));
const description = (id) =>
    registry ? id.replaceAll("_", " ") : id + " · " + labels[cases.indexOf(id)];
const option = (label, id) => new Option(label, id);
const options = (node, ids) =>
    node.replaceChildren(...ids.map((id) => option(description(id), id)));
const playbackID = "G4_E18_Chamorro_Event";
const external = () => get("case").value === playbackID;
options(get("case"), cases);
if (registry)
    get("case").add(
        option("Case 7 · Local CSV · Observation only", playbackID),
    );
get("case").add(option("All " + cases.length + " conditions", "all"), 0);
get("case").value = registry ? "G1_E1_1_Pure_60Hz" : "F34";
get("title").textContent = registry
    ? "Estimator catalog"
    : browserStudio
      ? "Method studio"
      : "Paired study";
get("intro").textContent = registry
    ? "Compare registry methods on a shared synthetic record."
    : browserStudio
      ? "Write a Python or C++ estimator, or load Wasm. Compare it against 16 controls on your device."
      : "Run the 16 P03 estimators on the same voltage samples.";
get("notice").textContent = registry
    ? "Diagnostic windows only. PI_GRU needs locally converted weights. Case 7 uses a local CSV and has no reference. Learned-model results are diagnostic only."
    : "RMSE uses the common finite sample grid. Blocks below 95% shared support in a window are withheld.";
get("protocol").textContent = registry
    ? "Registry diagnostic · Seed 40124 plus the block number. Up to 8,001 samples per window. Deterministic repeats add no independent observations. Sparse and dense methods can have very little common support. Use ofb matrix for full recordings."
    : "Panel diagnostic · Seed 2091217 and zero-based block number. 10 kHz, 60 Hz, 300 ms initialization. Onset covers (0, 20] ms and post covers (0, 500] ms. The analytical reference excludes the jump impulse. Each eligible block has equal weight. The pinned Python implementations run without JIT. Floating-point differences can change input hashes relative to desktop runs. This is an extension of the conference study.";
if (browserStudio) {
    get("notice").textContent =
        "Experimental Rust generator and scoring. Compare within one study only. " +
        get("notice").textContent;
    get("protocol").textContent +=
        " Studio uses fixed draws and Rust for simulation, ZCD and scoring. Roundoff can change sample hashes relative to panel-web-v1.";
}
get("pick").hidden = !registry;
get("add-method").hidden = registry;
get("acceleration").hidden = registry || !build.accelerator;
if (build.subspace)
    get("acceleration-detail").textContent =
        "WebAssembly runs the C++ implementations of IpDFT, TFT, Prony, ESPRIT and Koopman.";
get("remove-custom").onclick = () => {
    get("custom").value = "";
    configure();
};
get("trace").replaceChildren(...controls.map((id) => option(id, id)));
if (registry) {
    for (const name of build.catalog.methods) {
        const box = document.createElement("input"),
            label = document.createElement("label");
        box.type = "checkbox";
        box.value = name;
        box.disabled = Object.hasOwn(build.catalog.unsupported, name);
        box.checked = ["ZeroCrossing", "EKF_Freq"].includes(name);
        label.append(
            box,
            name +
                (box.disabled
                    ? " · local weights"
                    : name === "Baseline_Passthrough"
                      ? " · negative control"
                      : ""),
        );
        get("methods").append(label);
    }
}
const boxes = () => Array.from(get("methods").querySelectorAll("input"));
const chosen = () =>
    registry
        ? boxes()
              .filter((box) => box.checked && !box.disabled)
              .map((box) => box.value)
        : controls;
const results = new Map(),
    active = new Map();
let epoch = 0,
    running = false,
    plan,
    savedKey,
    db,
    restoring = true;
async function checksum(value) {
    return digest(new TextEncoder().encode(JSON.stringify(value)));
}
async function digest(bytes) {
    return Array.from(
        new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)),
        (v) => v.toString(16).padStart(2, "0"),
    ).join("");
}
const announce = (msg) => (get("state").textContent = msg);
const offer = (detail) =>
    window.dispatchEvent(new CustomEvent("ofb-results", { detail }));
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const visibleRows = () =>
    [...results.values()].sort(
        (a, b) => a.case.localeCompare(b.case) || a.block - b.block,
    );
const idOf = (row) => row.case + "." + row.block;
function valid(row, job) {
    if (
        !row ||
        row.case !== job.id ||
        row.block !== job.block ||
        row.subspace !== plan.subspace ||
        !same(row.methods, plan.methods) ||
        !/^[a-f0-9]{64}$/.test(row.input_sha256)
    )
        return false;
    if (registry)
        return (
            row.results?.length === plan.methods.length &&
            row.results.every(
                (r, i) =>
                    r.method === plan.methods[i] &&
                    [
                        "scored",
                        "invalid",
                        "observed",
                        "unavailable",
                        "method_error",
                    ].includes(r.status) &&
                    (r.common_rmse_hz === null ||
                        Number.isFinite(r.common_rmse_hz)),
            )
        );
    const keys = [
        "pre_shared",
        "pre_coverage",
        "pre",
        "onset_shared",
        "onset_coverage",
        "onset",
        "early_shared",
        "early",
        "recovery_shared",
        "recovery",
        "late_shared",
        "late",
        "post_shared",
        "post_coverage",
        "post",
        "startup_shared",
        "startup_coverage",
        "startup_mhz",
        "peak_mhz",
        "bias_mhz",
        "exposure_ms",
        "recovery_ms",
        "acquisition_ms",
    ];
    const scores = row.scores;
    const count = plan.methods.length;
    if (
        ![16, 17].includes(count) ||
        !Array.isArray(row.failures) ||
        new Set(row.failures).size !== row.failures.length ||
        row.failures.some((id) => !plan.methods.includes(id)) ||
        !scores ||
        Object.keys(scores).length !== keys.length ||
        keys.some(
            (key) =>
                !Array.isArray(scores[key]) ||
                scores[key].length !== count ||
                Object.keys(scores[key]).length !== count,
        )
    )
        return false;
    const fractionWidths = {
        pre_shared: 200,
        onset_shared: 200,
        early_shared: 800,
        recovery_shared: 2000,
        late_shared: 2000,
        post_shared: 5000,
        startup_shared: 2000,
    };
    const fractions = Object.keys(fractionWidths);
    if (
        fractions.some((key) =>
            scores[key].some(
                (x) =>
                    !Number.isFinite(x) ||
                    x < 0 ||
                    x > 1 ||
                    x !== scores[key][0] ||
                    x !==
                        Math.round(x * fractionWidths[key]) /
                            fractionWidths[key],
            ),
        )
    )
        return false;
    const coverageWidths = {
        pre_coverage: 200,
        onset_coverage: 200,
        post_coverage: 5000,
        startup_coverage: 2000,
    };
    const coverage = Object.keys(coverageWidths);
    if (
        coverage.some((key) =>
            scores[key].some(
                (x) =>
                    !Number.isFinite(x) ||
                    x < 0 ||
                    x > 1 ||
                    x !==
                        Math.round(x * coverageWidths[key]) /
                            coverageWidths[key],
            ),
        )
    )
        return false;
    for (const [shared, marginal] of [
        ["pre_shared", "pre_coverage"],
        ["onset_shared", "onset_coverage"],
        ["post_shared", "post_coverage"],
        ["startup_shared", "startup_coverage"],
    ]) {
        if (scores[marginal].some((x) => x + 1e-12 < scores[shared][0]))
            return false;
    }
    const postSamples = [
        ["onset_shared", 200],
        ["early_shared", 800],
        ["recovery_shared", 2000],
        ["late_shared", 2000],
    ].reduce((sum, [key, n]) => sum + Math.round(scores[key][0] * n), 0);
    if (postSamples !== Math.round(scores.post_shared[0] * 5000)) return false;
    const supported = [
        ["pre", "pre_shared"],
        ["onset", "onset_shared"],
        ["early", "early_shared"],
        ["recovery", "recovery_shared"],
        ["late", "late_shared"],
        ["post", "post_shared"],
        ["startup_mhz", "startup_shared"],
        ["peak_mhz", "post_shared"],
        ["bias_mhz", "post_shared"],
        ["exposure_ms", "post_shared"],
    ];
    for (const [key, fraction] of supported) {
        if (
            scores[key].some((x) =>
                scores[fraction][0] >= 0.95
                    ? !(
                          x !== null &&
                          Number.isFinite(x) &&
                          (key === "bias_mhz" || x >= 0)
                      )
                    : x !== null,
            )
        )
            return false;
    }
    const onTenthMs = (x) => Math.abs(x * 10 - Math.round(x * 10)) <= 1e-8;
    if (
        scores.recovery_ms.some((x) =>
            scores.post_shared[0] < 0.95
                ? x !== null
                : !(
                      x === null ||
                      (Number.isFinite(x) &&
                          x >= 0.1 &&
                          x <= 480.1 &&
                          onTenthMs(x))
                  ),
        )
    )
        return false;
    if (scores.exposure_ms.some((x) => x > 500 || !onTenthMs(x))) return false;
    for (const [i, x] of scores.acquisition_ms.entries()) {
        if (row.failures.includes(plan.methods[i])) {
            if (x !== null) return false;
            continue;
        }
        if (!Number.isFinite(x) || x < 0 || x > 800 || !onTenthMs(x)) return false;
        // Acquisition belongs to this method, not to the shared mask.
        // With no finite startup sample it can first acquire after 200 ms.
        const samples = Math.round(scores.startup_coverage[i] * 2000);
        const first = Math.round(x * 10);
        if (samples === 0 ? first < 2000 : first > 2000 - samples) return false;
    }
    for (const id of row.failures) {
        const i = plan.methods.indexOf(id);
        if (
            fractions.some((key) => scores[key][i] !== 0) ||
            coverage.some((key) => scores[key][i] !== 0) ||
            keys.some(
                (key) =>
                    !fractions.includes(key) &&
                    !coverage.includes(key) &&
                    scores[key][i] !== null,
            )
        )
            return false;
    }
    return true;
}
function openDB() {
    return new Promise((resolve, reject) => {
        const request = indexedDB.open("ofb-browser-060", 1);
        request.onupgradeneeded = () =>
            request.result.createObjectStore("blocks");
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
    });
}
function cache(action, ...args) {
    return new Promise((resolve, reject) => {
        const tx = db.transaction(
            "blocks",
            action === "getAll" ? "readonly" : "readwrite",
        );
        const req = tx.objectStore("blocks")[action](...args);
        tx.oncomplete = () => resolve(req.result);
        tx.onabort = () => reject(tx.error);
    });
}
function inMemory() {
    db = null;
    get("storage").textContent =
        "Browser storage unavailable. Progress is kept in this tab only. Export before leaving.";
}
const range = (key) => IDBKeyRange.bound(key + "|", key + "|\uffff");
async function configure() {
    const token = ++epoch;
    editor?.allowReview(false);
    restoring = true;
    get("local-data").hidden = !external();
    if (external()) {
        get("repeat").value = "1";
        get("slots").value = "1";
    }
    get("repeat").disabled = external();
    get("slots").disabled = external();
    const ids = get("case").value === "all" ? cases : [get("case").value];
    const blocks = +get("repeat").value;
    const draft = editor?.current;
    const file = registry ? null : (draft?.file ?? get("custom").files[0]);
    const methods = registry
        ? chosen()
        : file
          ? [...controls, draft?.label ?? "Wasm-v1"]
          : controls;
    let candidate;
    results.clear();
    get("shown").replaceChildren();
    get("done").hidden = true;
    offer(null);
    if (file || editor?.pending) {
        get("download").disabled = get("start").disabled = true;
        get("view").hidden =
            get("preview").hidden =
            get("forget").hidden =
                true;
        get("plan").textContent = "";
        if (editor?.pending)
            return announce("Prepare the method or choose controls only");
        if (file.size < 8 || file.size > 65536)
            return announce("Choose a Wasm v1 module up to 64 KiB");
        try {
            const digest = await crypto.subtle.digest(
                "SHA-256",
                await file.arrayBuffer(),
            );
            if (token !== epoch) return;
            candidate = Array.from(new Uint8Array(digest), (b) =>
                b.toString(16).padStart(2, "0"),
            ).join("");
        } catch {
            if (token === epoch) announce("Cannot read local module");
            return;
        }
    }
    const panelMethods = candidate ? methods : controls;
    get("trace").replaceChildren(...panelMethods.map((id) => option(id, id)));
    const assets = {};
    for (const [key, active, max] of [
        ["playback", external(), 45000000],
        ["weights", methods.includes("PI_GRU"), 1000000],
    ]) {
        const selected = active && get(key).files[0];
        if (!selected) continue;
        get("start").disabled = get("download").disabled = true;
        get("view").hidden = get("preview").hidden = true;
        if (!selected.size || selected.size > max)
            return announce("Invalid local file size");
        try {
            assets[key] = await digest(await selected.arrayBuffer());
        } catch {
            if (token === epoch) announce("Cannot read local file");
            return;
        }
        if (token !== epoch) return;
    }
    plan = {
        ...(Object.keys(assets).length ? { assets } : {}),
        ...(browserStudio
            ? { worker: build.worker, simulator: build.studio.runtime }
            : {}),
        ...(candidate ? { candidate } : {}),
        ...(draft ? { studio: draft.identity, worker: build.worker } : {}),
        ...(!registry && build.accelerator && get("accelerate").checked
            ? {
                  kernel: build.accelerator.sha256,
                  subspace: build.subspace?.sha256,
                  worker: build.worker,
              }
            : {}),
        protocol,
        engine,
        pyodide: build.pyodide,
        conditions: ids,
        blocks,
        methods,
    };
    savedKey = JSON.stringify(plan);
    get("chosen").textContent =
        methods.length <= 3
            ? "Methods · " + (methods.join(", ") || "Choose estimators")
            : methods.length + " methods selected";
    const count = editor
        ? editor.evaluations(ids.length, blocks, methods.length)
        : ids.length * blocks * methods.length;
    if (!count && editor) {
        get("start").disabled = true;
        return announce("Unsupported panel dimensions");
    }
    get("plan").textContent =
        ids.length +
        (ids.length === 1 ? " condition × " : " conditions × ") +
        blocks +
        (blocks === 1 ? " block × " : " blocks × ") +
        methods.length +
        " methods · " +
        count.toLocaleString("en-US") +
        " evaluations";
    get("cost").textContent =
        "Up to " +
        (build.bytes / 1048576).toFixed(1) +
        " MiB for the research engines, plus any selected language tools. Each worker needs a separate interpreter. " +
        (ids.length * blocks > 10
            ? "A full run can take many hours. Start with one block to estimate cost."
            : "Progress saves on this device when storage is available.");
    get("start").disabled = true;
    get("download").disabled = true;
    get("view").hidden = true;
    get("preview").hidden = true;
    get("done").hidden = true;
    get("forget").hidden = true;
    announce("Checking this device…");
    try {
        if (db) {
            const records = await cache("getAll", range(savedKey));
            if (token !== epoch) return;
            for (const entry of records) {
                const row = entry.row;
                if (entry.sha !== (await checksum([savedKey, row])))
                    throw Error("Damaged checkpoint");
                if (token !== epoch) return;
                if (
                    !row ||
                    !ids.includes(row.case) ||
                    !Number.isInteger(row.block) ||
                    row.block < 0 ||
                    row.block >= blocks ||
                    !valid(row, { id: row.case, block: row.block }) ||
                    results.has(idOf(row))
                )
                    throw Error("Invalid checkpoint");
                results.set(idOf(row), row);
            }
        }
    } catch {
        if (token !== epoch) return;
        results.clear();
        inMemory();
    }
    if (token !== epoch) return;
    restoring = false;
    update(
        results.size
            ? "Restored locally"
            : methods.length
              ? "Ready"
              : "Choose a method",
    );
}
const average = (values) => {
    const finite = values.filter(Number.isFinite);
    return finite.length
        ? finite.reduce((n, v) => n + v, 0) / finite.length
        : null;
};
const display = (v) =>
    Number.isFinite(v)
        ? v !== 0 && Math.abs(v) < 0.0001
            ? v.toExponential(3)
            : v.toFixed(4)
        : "—";
function draw() {
    const sample = results.get(get("shown").value + ".0")?.plot;
    get("preview").hidden = !sample;
    if (!sample) return;
    const canvas = get("trace-chart"),
        w = canvas.clientWidth,
        h = canvas.clientHeight,
        d = devicePixelRatio || 1;
    canvas.width = w * d;
    canvas.height = h * d;
    const ctx = canvas.getContext("2d");
    ctx.scale(d, d);
    const k = plan.methods.indexOf(get("trace").value),
        prediction = sample.series[k];
    const times = sample.t.map((v) => v * 1000);
    const values = [...prediction, ...sample.ref].filter(Number.isFinite);
    const lo = Math.min(...values) - 0.05,
        hi = Math.max(...values) + 0.05;
    const x = (t) => 62 + ((t + 300) * (w - 80)) / 800,
        y = (v) => 12 + ((hi - v) * (h - 44)) / (hi - lo);
    ctx.font = "12px system-ui";
    ctx.textAlign = "right";
    ctx.fillStyle = "#d9e8f4";
    for (let i = 0; i <= 4; i++) {
        const v = lo + ((hi - lo) * i) / 4;
        ctx.fillText(v.toFixed(2), 53, y(v) + 4);
        ctx.strokeStyle = "#395068";
        ctx.beginPath();
        ctx.moveTo(62, y(v));
        ctx.lineTo(w - 18, y(v));
        ctx.stroke();
    }
    ctx.textAlign = "center";
    for (const t of [-300, -100, 0, 100, 300, 500]) {
        ctx.fillText(String(t), x(t), h - 9);
        if (!t) {
            ctx.strokeStyle = "#88a9c5";
            ctx.beginPath();
            ctx.moveTo(x(t), 12);
            ctx.lineTo(x(t), h - 32);
            ctx.stroke();
        }
    }
    for (const [i, row] of [prediction, sample.ref].entries()) {
        ctx.beginPath();
        ctx.setLineDash(i ? [5, 4] : []);
        ctx.lineWidth = 1.8;
        ctx.strokeStyle = i ? "white" : "#c0f785";
        let connected = false;
        row.forEach((v, j) => {
            if (!Number.isFinite(v)) {
                connected = false;
                return;
            }
            if (connected) ctx.lineTo(x(times[j]), y(v));
            else ctx.moveTo(x(times[j]), y(v));
            connected = true;
        });
        ctx.stroke();
    }
    get("trace-caption").textContent =
        get("shown").value + " · Block 1 · Hz · 1 in 20 samples";
    get("trace-data-caption").textContent =
        get("shown").value + " · Block 1 · " + get("trace").value + " estimate and reference";
    if (get("trace-data").open) {
        get("trace-data-rows").replaceChildren(
            ...times.map((time, i) => {
            const row = document.createElement("tr");
            const timeCell = document.createElement("th");
            timeCell.scope = "row";
            timeCell.textContent = time.toFixed(1);
            row.append(timeCell);
            for (const value of [display(sample.ref[i]), display(prediction[i])]) {
                const cell = document.createElement("td");
                cell.textContent = value;
                row.append(cell);
            }
            return row;
            }),
        );
    }
}
get("trace-data").addEventListener("toggle", () => {
    if (get("trace-data").open) draw();
});
function tableRow(data, head = false) {
    const row = document.createElement("tr");
    for (const [index, text] of data.entries()) {
        const cell = document.createElement(head || (!head && index === 0) ? "th" : "td");
        if (cell instanceof HTMLTableCellElement && cell.tagName === "TH")
            cell.scope = head ? "col" : "row";
        cell.textContent = text;
        row.append(cell);
    }
    return row;
}
function render() {
    const id = get("shown").value;
    const list = Array.from({ length: plan.blocks }, (_, i) =>
        results.get(id + "." + i),
    ).filter(Boolean);
    if (!list.length) return;
    get("cols").replaceChildren(
        tableRow(
            registry
                ? [
                      "Method",
                      "Scored blocks",
                      "Common samples",
                      "Individual (Hz)",
                      "Common (Hz)",
                      "Status",
                  ]
                : [
                      "Method",
                      "Valid samples",
                      "Onset (mHz)",
                      "Post (mHz)",
                      "Late (mHz)",
                      "Failures",
                  ],
            true,
        ),
    );
    const uniqueInputs = new Set(list.map((r) => r.input_sha256)).size;
    const eligible = list.filter((r) =>
        registry
            ? r.common_samples > 0 &&
              r.results.every(
                  (v) =>
                      v.status === "scored" &&
                      Number.isFinite(v.common_rmse_hz),
              )
            : r.scores.post_shared[0] >= 0.95,
    );
    const scores = [];
    let failures = 0;
    const rows = plan.methods.map((name, i) => {
        if (registry) {
            const series = list.map((row) => row.results[i]),
                ok = series.filter((r) => r.status === "scored");
            const common = average(
                eligible.map((r) => r.results[i].common_rmse_hz),
            );
            scores.push(common);
            failures += series.length - ok.length;
            return tableRow([
                name,
                ok.length + " / " + list.length,
                ok.reduce((n, r) => n + r.common_samples, 0),
                display(average(ok.map((r) => r.rmse_hz))),
                display(common),
                [
                    ...new Set(
                        series.map(
                            (r) =>
                                r.reason ||
                                (r.status === "observed"
                                    ? r.valid_samples + " valid"
                                    : r.status),
                        ),
                    ),
                ].join(", "),
            ]);
        }
        const avg = (key) => average(list.map((row) => row.scores[key][i]));
        const missed = list.filter((row) => row.failures.includes(name)).length;
        failures += missed;
        scores.push(avg("post") === null ? null : avg("post") / 1000);
        return tableRow([
            name,
            (avg("post_coverage") * 100).toFixed(2) + "%",
            display(avg("onset")),
            display(avg("post")),
            display(avg("late")),
            missed,
        ]);
    });
    get("rows").replaceChildren(...rows);
    const validBlocks = eligible.length;
    const minimumShared =
        registry && validBlocks
            ? Math.min(...eligible.map((r) => r.common_samples / r.samples))
            : 0;
    const canReport =
        !registry ||
        (validBlocks === plan.blocks &&
            minimumShared >= 0.95 &&
            minimumShared <= 1);
    get("support").textContent =
        list.length +
        " / " +
        plan.blocks +
        (plan.blocks === 1 ? " block · " : " blocks · ") +
        uniqueInputs +
        (uniqueInputs === 1 ? " distinct input · " : " distinct inputs · ") +
        validBlocks +
        " with " +
        (registry
            ? "common samples for all requested methods. " +
              (validBlocks
                  ? "Minimum shared coverage " +
                    (100 * minimumShared).toFixed(2) +
                    "%. "
                  : "") +
              (canReport
                  ? ""
                  : "Sharing requires at least 95% overlap in every block.")
            : "at least 95% shared post-event support. Window means use eligible blocks only.");
    if (external())
        get("support").textContent =
            "Observation only · 39,001 samples after calibration · no reference or RMSE.";
    draw();
    offer(
        !running &&
            results.size === total() &&
            validBlocks &&
            !plan.kernel &&
            !plan.studio &&
            !browserStudio &&
            !plan.methods.includes("PI_GRU") &&
            canReport
            ? {
                  protocol,
                  engine,
                  candidate: plan.candidate,
                  ...(registry ? { minimumShared } : {}),
                  scenario: id,
                  uniqueInputs,
                  conditions: plan.conditions.length,
                  blocks: plan.blocks,
                  methods: plan.methods,
                  scores,
                  valid: validBlocks,
                  failures,
              }
            : null,
    );
}
function total() {
    return plan.conditions.length * plan.blocks;
}
function update(label) {
    const n = results.size;
    get("done").max = total();
    get("done").value = n;
    get("done").hidden = !n && !running;
    announce(label + (n || running ? " · " + n + " / " + total() : ""));
    const missing = external() && !get("playback").files.length;
    get("start").disabled =
        restoring || !plan.methods.length || n === total() || missing;
    if (missing && !n) announce("Choose the archived CSV");
    get("start").textContent =
        n === total() ? "Finished" : n ? "Resume" : "Run study";
    const fromStart = document.activeElement === get("start");
    const fromStop = document.activeElement === get("stop");
    get("start").hidden = running;
    get("stop").hidden = !running;
    get("download").disabled = !n || running;
    if (running && fromStart) get("stop").focus();
    if (!running && fromStop)
        get(n === total() ? "download" : "start").focus();
    editor?.allowReview(!!plan.studio && !running && n === total());
    get("forget").hidden = !n || running;
    get("view").hidden = !n;
    if (!n) return;
    const current = get("shown").value;
    const ids = plan.conditions.filter(
        (id) =>
            results.has(id + ".0") ||
            Array.from({ length: plan.blocks }, (_, i) =>
                results.has(id + "." + i),
            ).some(Boolean),
    );
    if (ids.length !== get("shown").options.length) {
        options(get("shown"), ids);
        if (ids.includes(current)) get("shown").value = current;
    }
    render();
}
function finish(label) {
    editor?.queue?.queue_cancel();
    epoch++;
    running = false;
    for (const [w, t] of active) {
        clearTimeout(t);
        w.terminate();
    }
    active.clear();
    for (const id of [
        "case",
        "repeat",
        "slots",
        "all",
        "clear",
        "playback",
        "custom",
        "remove-custom",
        "accelerate",
        "weights",
    ])
        get(id).disabled = false;
    for (const box of boxes())
        box.disabled = box.value === "PI_GRU" && !get("weights").files.length;
    get("repeat").disabled = get("slots").disabled = external();
    editor?.lock(false);
    update(label);
}
function run() {
    if (
        running ||
        restoring ||
        !plan.methods.length ||
        results.size === total()
    )
        return;
    const token = ++epoch,
        start = performance.now(),
        previous = results.size;
    const queue = editor?.queue;
    const jobs = [];
    if (queue) {
        if (queue.queue_reset(plan.conditions.length, plan.blocks) !== total())
            return finish("Interrupted · Invalid schedule");
        for (const row of results.values()) {
            const index =
                plan.conditions.indexOf(row.case) * plan.blocks + row.block;
            if (queue.queue_complete(index) !== 1)
                return finish("Interrupted · Invalid checkpoint");
        }
    } else {
        for (const id of plan.conditions)
            for (let block = 0; block < plan.blocks; block++)
                if (!results.has(id + "." + block)) jobs.push({ id, block });
        // Only the legacy Python path reuses identical observation prefixes.
        if (plan.kernel && !plan.subspace)
            jobs.sort((a, b) => a.block - b.block);
    }
    running = true;
    editor?.lock(true);
    offer(null);
    for (const id of [
        "case",
        "repeat",
        "slots",
        "all",
        "clear",
        "playback",
        "custom",
        "remove-custom",
        "accelerate",
        "weights",
    ])
        get(id).disabled = true;
    boxes().forEach((box) => (box.disabled = true));
    update("Loading WebAssembly");
    const fail = (why) => {
        if (token === epoch) finish("Interrupted · " + why);
    };
    function next(w) {
        const index = queue ? queue.queue_next() : -1;
        const job = queue
            ? index < 0
                ? null
                : {
                      id: plan.conditions[Math.floor(index / plan.blocks)],
                      block: index % plan.blocks,
                  }
            : jobs.shift();
        if (!job) {
            w.terminate();
            active.delete(w);
            return;
        }
        active.set(
            w,
            setTimeout(() => fail("Worker timed out"), 900000),
        );
        w.onerror = () => fail("Worker error");
        w.onmessageerror = () => fail("Bad worker response");
        w.onmessage = async ({ data }) => {
            if (token !== epoch) return;
            if (data.progress) {
                announce(
                    job.id +
                        " · " +
                        data.progress +
                        " · " +
                        results.size +
                        " / " +
                        total(),
                );
                return;
            }
            clearTimeout(active.get(w));
            if (data.error) return fail(data.error);
            const row = data.result;
            if (!valid(row, job) || results.has(idOf(row)))
                return fail("Invalid block");
            if (db)
                try {
                    const key = savedKey;
                    const sha = await checksum([key, row]);
                    if (token !== epoch) return;
                    await cache("put", { row, sha }, key + "|" + idOf(row));
                } catch {
                    inMemory();
                }
            if (token !== epoch) return;
            // Commit the checkpoint before reporting completion, even with four workers.
            if (
                queue &&
                (queue.queue_complete(index) !== 1 ||
                    queue.queue_done() !== results.size + 1)
            )
                return fail("Invalid completion");
            results.set(idOf(row), row);
            if (results.size === total()) return finish("Finished");
            const remaining =
                ((performance.now() - start) / (results.size - previous)) *
                (total() - results.size);
            update(
                "Running · about " + Math.ceil(remaining / 60000) + " min left",
            );
            next(w);
        };
        w.postMessage({
            candidate: plan.candidate,
            kernel: plan.kernel,
            subspace: plan.subspace,
            source: plan.candidate
                ? (editor?.current?.file ?? get("custom").files[0])
                : null,
            language: plan.studio?.language,
            rust: browserStudio,
            playback: external() ? get("playback").files[0] : null,
            weights: plan.methods.includes("PI_GRU")
                ? get("weights").files[0]
                : null,
            kind,
            ...job,
            methods: plan.methods,
            plot: job.block === 0,
        });
    }
    try {
        const count = Math.min(+get("slots").value, total() - previous, 4);
        for (let i = 0; i < count; i++) next(new Worker(build.worker));
    } catch (error) {
        fail(String(error));
    }
}
get("start").onclick = run;
get("stop").onclick = () => finish("Cancelled");
get("forget").onclick = async () => {
    if (
        running ||
        !confirm(
            "Remove the saved blocks for this exact plan from this device?",
        )
    )
        return;
    try {
        if (db) await cache("delete", range(savedKey));
    } catch {
        inMemory();
    }
    const restoreFocus = document.activeElement === get("forget");
    await configure();
    if (restoreFocus && document.activeElement === document.body)
        get("start").focus();
};
get("download").onclick = () => {
    const data = {
        ...plan,
        complete: results.size === total(),
        records: visibleRows(),
    };
    const a = document.createElement("a");
    a.href = URL.createObjectURL(
        new Blob([JSON.stringify(data)], { type: "application/json" }),
    );
    a.download = protocol + ".json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
for (const id of [
    "case",
    "repeat",
    "methods",
    "playback",
    "custom",
    "accelerate",
])
    get(id).onchange = configure;
get("weights").onchange = () => {
    const box = boxes().find((b) => b.value === "PI_GRU");
    box.disabled = !get("weights").files.length;
    box.checked = !box.disabled;
    configure();
};
get("all").onclick = get("clear").onclick = (event) => {
    boxes().forEach(
        (b) => (b.checked = !b.disabled && event.currentTarget.id === "all"),
    );
    configure();
};
get("trace").onchange = draw;
get("shown").onchange = render;
addEventListener("resize", () => {
    if (results.size) draw();
});
addEventListener("hashchange", () => {
    if (window.__ofbStudioHashChange?.()) return;
    location.reload();
});
if ("serviceWorker" in navigator)
    navigator.serviceWorker.register("sw.js").catch(() => {});
openDB()
    .then((value) => {
        db = value;
        get("storage").textContent =
            "Completed blocks are saved in this browser for the same plan and engine. Export to keep a permanent copy.";
    })
    .catch(inMemory)
    .finally(async () => {
        if (
            build.studio &&
            !registry &&
            (browserStudio || !build.studio.browser)
        ) {
            try {
                editor = await openStudio();
            } catch (error) {
                return announce("Method editor unavailable · " + String(error));
            }
        }
        await configure();
    });
