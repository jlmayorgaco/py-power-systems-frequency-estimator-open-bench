type Trial = {
    id: number;
    updates: number[];
    v: Float64Array;
    ref: Float64Array;
    series: Float64Array[];
};
type Spec = { hz: number; delay: number };
type Config = {
    scenario: string;
    total: number;
    methods: string[];
    spec: Spec | null;
    candidate: string | null;
    engine: string;
};
const el = (id: string) => document.getElementById(id)!;
const select = (id: string) => el(id) as HTMLSelectElement;
const input = (id: string) => el(id) as HTMLInputElement;
const button = (id: string) => el(id) as HTMLButtonElement;
const canvas = el("plot") as HTMLCanvasElement;
const state = (s: string) => (el("state").textContent = s);
const sha = async (data: ArrayBuffer) =>
    Array.from(
        new Uint8Array(await crypto.subtle.digest("SHA-256", data)),
        (x) => x.toString(16).padStart(2, "0"),
    ).join("");
const engine = "ENGINE_SHA";
let loaded: WebAssembly.Module;
let config: Config | undefined,
    runId = 0,
    active = false,
    preview = false;
const pool = new Map<Worker, number>(),
    records = new Map<number, Trial>();
const order = () => Array.from(records.values()).sort((a, b) => a.id - b.id);
const count = () => (select("kind").value === "off" ? 2 : 3);
function estimate() {
    const n = +select("blocks").value,
        k = count();
    el("estimate").textContent =
        "Plan · " +
        n +
        " blocks × " +
        k +
        " methods = " +
        n * k +
        " evaluations · " +
        ((n * (2 + k) * 8001 * 8) / 1048576).toFixed(1) +
        " MiB of traces · local only";
}
function score(r: Trial) {
    const sums = r.series.map(() => 0),
        valid = sums.slice();
    let shared = 0;
    for (let i = 3001; i <= 8000; i++) {
        let ok = true;
        r.series.forEach((s, j) => {
            if (Number.isFinite(s[i])) valid[j]++;
            else ok = false;
        });
        if (ok) {
            shared++;
            r.series.forEach((s, j) => (sums[j] += (s[i] - r.ref[i]) ** 2));
        }
    }
    return {
        shared,
        valid,
        rmse: sums.map((x) => (shared >= 4750 ? Math.sqrt(x / shared) : null)),
    };
}
function results() {
    const list = order(),
        scores = list.map(score);
    const kept = scores.filter((s) => s.shared >= 4750);
    const table = el("metrics");
    table.replaceChildren();
    el("mask-impact").textContent = "";
    const publish =
        !active && !preview && config && list.length === config.total;
    window.dispatchEvent(
        new CustomEvent("ofb-results", {
            detail:
                publish && config
                    ? {
                          protocol: "241-v1",
                          engine: config.engine,
                          scenario: config.scenario,
                          blocks: config.total,
                          conditions: 1,
                          methods: config.methods,
                          scores: config.methods.map((_, i) =>
                              kept.length
                                  ? kept.reduce((s, x) => s + x.rmse[i]!, 0) /
                                    kept.length
                                  : null,
                          ),
                          valid: kept.length,
                          failures: 0,
                          candidate: config.candidate,
                          spec: config.spec,
                      }
                    : null,
        }),
    );
    if (!config || !list.length) {
        el("support").textContent = "No blocks available.";
        return;
    }
    const means = config.methods.map(
        (_, i) => kept.reduce((a, s) => a + s.rmse[i]!, 0) / kept.length,
    );
    // A candidate can exclude a transient for every method. Recompute the
    // two-control comparison independently, including its own eligible blocks.
    // Only the original all-method scores belong in 241-v1 exports and reports.
    const withCandidate = config.methods.length > 2;
    const controls = withCandidate
        ? list.map((r) => score({ ...r, series: r.series.slice(0, 2) }))
        : scores;
    const fixed = withCandidate
        ? controls.filter((s) => s.shared >= 4750)
        : kept;
    const controlScores = [0, 1].map((i) => {
        if (!fixed.length) return "Withheld";
        const sum = fixed.reduce((a, s) => a + s.rmse[i]!, 0);
        return (sum / fixed.length).toFixed(6);
    });
    if (withCandidate) {
        const lost = controls.reduce(
            (n, s, i) => n + s.shared - scores[i].shared,
            0,
        );
        el("mask-impact").textContent =
            `Controls only · ${fixed.length} / ${list.length} eligible blocks. ` +
            (lost
                ? `The candidate excludes ${lost.toLocaleString("en-US")} additional ` +
                  (lost === 1 ? "sample" : "samples") +
                  " from the shared comparison. This can hide a transient."
                : "The candidate excludes no additional samples.");
    }
    config.methods.forEach((name, i) => {
        const row = document.createElement("tr");
        const valid = scores.reduce((a, s) => a + s.valid[i], 0);
        for (const label of [
            name,
            valid + " / " + 5000 * list.length,
            i < 2 ? String(list.reduce((n, r) => n + r.updates[i], 0)) : "—",
            kept.length ? means[i].toFixed(6) : "Withheld",
            i && kept.length ? (means[i] - means[0]).toFixed(6) : "—",
            controlScores[i] ?? "—",
        ]) {
            const td = document.createElement(row.cells.length === 0 ? "th" : "td");
            if (td.tagName === "TH") td.scope = "row";
            td.textContent = label;
            row.append(td);
        }
        table.append(row);
    });
    el("support").textContent =
        (preview ? "Preview · " : "") +
        kept.length +
        " / " +
        list.length +
        " loaded blocks meet 95% shared support · " +
        (list.length - kept.length) +
        " withheld · " +
        (config.total - list.length) +
        " missing";
}
function plotData(from: number, to: number) {
    const r = records.get(0);
    const details = el("plot-data") as HTMLDetailsElement;
    if (!r || !config || !details.open) return;
    const head = document.createElement("tr");
    for (const title of [
        "Time from event (ms)",
        "Voltage (pu)",
        "Reference (Hz)",
        ...config.methods.flatMap((name) => [
            name + " estimate (Hz)",
            name + " error (Hz)",
        ]),
    ]) {
        const cell = document.createElement("th");
        cell.scope = "col";
        cell.textContent = title;
        head.append(cell);
    }
    el("plot-data-head").replaceChildren(head);
    el("plot-data-caption").textContent =
        "Block 1 · " +
        (input("zoom").checked ? "zoomed onset" : "full event") +
        " · values match the displayed trace";
    const rows = document.createDocumentFragment();
    const cellText = (value: number) =>
        Number.isFinite(value) ? value.toFixed(4) : "—";
    for (let i = from; i <= to; i++) {
        const row = document.createElement("tr");
        const time = document.createElement("th");
        time.scope = "row";
        time.textContent = ((i - 3000) / 10).toFixed(1);
        row.append(time);
        for (const value of [r.v[i], r.ref[i]]) {
            const cell = document.createElement("td");
            cell.textContent = cellText(value);
            row.append(cell);
        }
        r.series.forEach((series) => {
            const estimate = series[i];
            const error =
                Number.isFinite(estimate) && Number.isFinite(r.ref[i])
                    ? estimate - r.ref[i]
                    : NaN;
            for (const value of [estimate, error]) {
                const cell = document.createElement("td");
                cell.textContent = cellText(value);
                row.append(cell);
            }
        });
        rows.append(row);
    }
    el("plot-data-rows").replaceChildren(rows);
}
el("plot-data").addEventListener("toggle", () => {
    if ((el("plot-data") as HTMLDetailsElement).open) plot();
});
function plot() {
    const w = canvas.clientWidth,
        h = canvas.clientHeight,
        d = devicePixelRatio || 1;
    canvas.width = w * d;
    canvas.height = h * d;
    const ctx = canvas.getContext("2d")!;
    ctx.scale(d, d);
    const r = records.get(0);
    if (!r) {
        el("plot-data-head").replaceChildren();
        el("plot-data-rows").replaceChildren();
        el("plot-data-caption").textContent = "";
        return;
    }
    const zoom = input("zoom").checked,
        from = zoom ? 2800 : 2500,
        to = zoom ? 3600 : 5500;
    plotData(from, to);
    const start = w < 560 ? 60 : 96,
        stop = w - 14,
        step = (stop - start) / (to - from);
    const x = (i: number) => start + (i - from) * step;
    const colors = ["#bef48a", "#ff9372", "#d6a2ff"];
    const panels = [
        [r.v],
        [...r.series, r.ref],
        r.series.map((s) => s.map((v, i) => v - r.ref[i])),
    ];
    const ticks = zoom ? (w < 560 ? 4 : 8) : w < 560 ? 3 : 6;
    ctx.font = "12px system-ui";
    panels.forEach((series, j) => {
        const top = j * 119 + 23,
            bottom = top + 82;
        let lo = Infinity,
            hi = -Infinity;
        for (const s of series)
            for (let i = from; i <= to; i++)
                if (Number.isFinite(s[i])) {
                    lo = Math.min(lo, s[i]);
                    hi = Math.max(hi, s[i]);
                }
        if (!Number.isFinite(lo)) {
            lo = -1;
            hi = 1;
        }
        const pad = Math.max((hi - lo) * 0.08, 0.01);
        lo -= pad;
        hi += pad;
        const y = (a: number) =>
            bottom - ((a - lo) / (hi - lo)) * (bottom - top);
        ctx.textAlign = "left";
        ctx.fillStyle = "#e1eef7";
        ctx.fillText(
            ["Voltage (pu)", "Frequency (Hz)", "Error (Hz)"][j],
            0,
            top - 8,
        );
        ctx.strokeStyle = "#25425d";
        ctx.lineWidth = 1;
        for (let k = 0; k <= ticks; k++) {
            const i = from + ((to - from) * k) / ticks;
            ctx.beginPath();
            ctx.moveTo(x(i), top);
            ctx.lineTo(x(i), bottom);
            ctx.stroke();
            if (j === 2) {
                ctx.fillStyle = "#bed3e5";
                ctx.textAlign = "center";
                ctx.fillText(String((i - 3000) / 10), x(i), bottom + 21);
            }
        }
        ctx.textAlign = "right";
        for (const a of [lo, (lo + hi) / 2, hi]) {
            ctx.fillStyle = "#bed3e5";
            ctx.fillText(
                (Math.abs(a) < 0.005 ? 0 : a).toFixed(2),
                start - 8,
                y(a) + 4,
            );
            ctx.beginPath();
            ctx.moveTo(start, y(a));
            ctx.lineTo(stop, y(a));
            ctx.stroke();
        }
        ctx.strokeStyle = "#90b2c8";
        ctx.setLineDash([3, 4]);
        ctx.beginPath();
        ctx.moveTo(x(3000), top);
        ctx.lineTo(x(3000), bottom);
        ctx.stroke();
        series.forEach((s, k) => {
            ctx.lineWidth = 1.7;
            ctx.setLineDash(s === r.ref ? [6, 5] : []);
            ctx.strokeStyle =
                j === 0 ? "#64defa" : s === r.ref ? "white" : colors[k];
            ctx.beginPath();
            let segment = false;
            for (let i = from; i <= to; i++) {
                if (!Number.isFinite(s[i])) {
                    segment = false;
                    continue;
                }
                if (segment) ctx.lineTo(x(i), y(s[i]));
                else ctx.moveTo(x(i), y(s[i]));
                segment = true;
            }
            ctx.stroke();
        });
        ctx.setLineDash([]);
    });
}
function finishRun(message: string) {
    runId++;
    for (const [w, t] of pool) {
        clearTimeout(t);
        w.terminate();
    }
    pool.clear();
    active = false;
    for (const id of ["scenario", "blocks", "workers", "kind", "spec", "file"])
        (el(id) as HTMLInputElement).disabled = false;
    const resume = config && !preview && records.size < config.total;
    const wasCancelling = document.activeElement === button("cancel");
    button("cancel").hidden = true;
    button("run").hidden = false;
    if (wasCancelling) button("run").focus();
    button("run").textContent = resume ? "▶  Resume" : "▶  Run benchmark";
    button("save").disabled = preview || !records.size;
    state(message);
    results();
    plot();
}
const saved = new Map<number, { v: Float64Array; ref: Float64Array }>();
function clearResults() {
    records.clear();
    config = undefined;
    preview = false;
    finishRun("Ready");
    el("progress").hidden = true;
    estimate();
}
async function launch(sample = false) {
    if (active || !loaded) return;
    const token = ++runId;
    active = true;
    const fromRun = document.activeElement === button("run");
    button("run").hidden = true;
    button("cancel").hidden = false;
    if (fromRun) button("cancel").focus();
    button("save").disabled = true;
    for (const id of ["scenario", "blocks", "workers", "kind", "spec", "file"])
        (el(id) as HTMLInputElement).disabled = true;
    try {
        const scenario = select("scenario").value,
            total = sample ? 1 : +select("blocks").value,
            workers = +select("workers").value;
        const kind = select("kind").value;
        if (
            !["off", "constant", "wasm"].includes(kind) ||
            !["ramp", "jump", "sag"].includes(scenario) ||
            ![1, 10, 60, 120].includes(total) ||
            ![1, 2, 4].includes(workers)
        )
            throw Error("Unsupported plan. Use ofb --help.");
        let bytes: ArrayBuffer | undefined,
            spec: Spec | null = null;
        if (kind === "wasm") {
            const f = input("file").files?.[0];
            if (!f || !f.size || f.size > 65536)
                throw Error("Choose a module up to 64 KiB");
            bytes = await f.arrayBuffer();
        } else if (kind === "constant") {
            const c = JSON.parse(input("spec").value);
            if (
                !c ||
                Object.keys(c).sort().join() !== "delay,hz" ||
                !Number.isFinite(c.hz) ||
                c.hz < 40 ||
                c.hz > 80 ||
                !Number.isInteger(c.delay) ||
                c.delay < 0 ||
                c.delay > 800
            )
                throw Error("Invalid control JSON");
            spec = { hz: c.hz, delay: c.delay };
        }
        const methods = ["ZeroCrossing", "EKF_Freq"];
        if (kind !== "off") methods.push(bytes ? "Wasm-v1" : "Constant");
        const next = {
            total,
            scenario,
            methods,
            spec,
            candidate: bytes ? await sha(bytes) : null,
            engine,
        };
        if (runId !== token) return;
        if (
            preview ||
            records.size === total ||
            JSON.stringify(next) !== JSON.stringify(config)
        )
            records.clear();
        config = next;
        preview = sample;
        el("legend").hidden = methods.length === 2;
        const queue = Array.from({ length: total }, (_, i) => i).filter(
            (i) => !records.has(i),
        );
        const progress = el("progress") as HTMLProgressElement;
        progress.max = total;
        progress.value = records.size;
        progress.hidden = sample;
        state("Running · " + records.size + " / " + total);
        results();
        plot();
        function assign(w: Worker) {
            const id = queue.shift();
            if (id === undefined) return;
            const fail = (why: string) => {
                if (token === runId) finishRun("Incomplete · " + why);
            };
            w.onerror = () => fail("Worker failed");
            w.onmessageerror = () => fail("Invalid response");
            w.onmessage = ({ data: r }) => {
                if (token !== runId) return;
                clearTimeout(pool.get(w));
                if (r.error) return fail(r.error.slice(0, 140));
                if (
                    r.id !== id ||
                    !Array.isArray(r.updates) ||
                    r.updates.length !== 2 ||
                    !r.updates.every(
                        (v: number) =>
                            Number.isInteger(v) && v >= 0 && v <= 5000,
                    ) ||
                    records.has(id) ||
                    !Array.isArray(r.series) ||
                    r.series.length !== methods.length ||
                    ![r.v, r.ref, ...r.series].every(
                        (a) => a instanceof Float64Array && a.length === 8001,
                    )
                )
                    return fail("Invalid block");
                records.set(id, r);
                saved.set(id, { v: r.v, ref: r.ref });
                progress.value = records.size;
                if (!id) plot();
                if (records.size === total)
                    finishRun(
                        sample
                            ? "Preview · 1 block"
                            : "Complete · " + total + " / " + total,
                    );
                else {
                    state("Running · " + records.size + " / " + total);
                    assign(w);
                }
            };
            pool.set(
                w,
                window.setTimeout(() => fail("Worker timeout"), 5000),
            );
            const trace = saved.get(id);
            const copy = trace
                ? { v: trace.v.slice(), ref: trace.ref.slice() }
                : null;
            w.postMessage(
                { id, module: loaded, scenario, bytes, spec, copy },
                copy ? [copy.v.buffer, copy.ref.buffer] : [],
            );
        }
        const slots = Math.min(workers, queue.length);
        for (let k = 0; k < slots; k++) assign(new Worker("WORKER_FILE"));
    } catch (e) {
        if (runId === token) finishRun(String(e));
    }
}
button("run").onclick = () => launch();
button("cancel").onclick = () =>
    finishRun("Cancelled · " + records.size + " retained");
input("zoom").onchange = plot;
window.addEventListener("resize", plot);
for (const id of ["scenario", "blocks", "kind", "file", "spec"])
    el(id).onchange = () => {
        if (id === "scenario" || id === "blocks") saved.clear();
        clearResults();
    };
button("save").onclick = () => {
    if (active || !config || preview) return;
    const trials = order().map((r) => ({
        id: r.id,
        score: score(r),
        samples: r.series.map((a) => Array.from(a.subarray(3001))),
    }));
    const payload = {
        protocol: "241-v1",
        scope: "exploratory",
        ...config,
        complete: trials.length === config.total,
        trials,
    };
    const link = document.createElement("a");
    link.href = URL.createObjectURL(
        new Blob([JSON.stringify(payload)], { type: "application/json" }),
    );
    link.download = "results.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
};
async function init() {
    document
        .querySelector(".protocols a")
        ?.setAttribute("aria-current", "page");
    estimate();
    if (
        !globalThis.Worker ||
        !globalThis.WebAssembly ||
        !globalThis.crypto?.subtle
    )
        throw Error("Workers, secure context and Wasm required");
    const m = await fetch("manifest.json", { cache: "no-cache" }).catch(
        async (err) => {
            const asset = await caches.match("manifest.json");
            if (!asset) throw err;
            return asset;
        },
    );
    if (!m.ok) throw Error("Missing manifest");
    const manifest = await m.json(),
        asset = manifest.modules?.portable;
    if (
        manifest.schema !== "ofb-wire-v2" ||
        asset?.sha256 !== engine ||
        asset.file !== "portable." + engine.slice(0, 16) + ".wasm"
    )
        throw Error("Stale manifest");
    const response = await fetch(asset.file);
    if (
        !response.ok ||
        response.headers.get("Content-Type")?.split(";")[0] !==
            "application/wasm"
    )
        throw Error("Missing Wasm or wrong MIME");
    const bytes = await response.arrayBuffer();
    if (bytes.byteLength !== asset.bytes || (await sha(bytes)) !== engine)
        throw Error("Corrupt Wasm");
    loaded = await WebAssembly.compile(bytes);
    el("mode").textContent = "Local WebAssembly";
    el("caps").textContent =
        "Workers available · Portable engine · " +
        (crossOriginIsolated ? "Isolated" : "Ordinary") +
        " origin · " +
        asset.bytes +
        " Wasm bytes · Resume uses validated blocks in this tab only.";
    button("run").disabled = false;
    if ("serviceWorker" in navigator)
        navigator.serviceWorker.register("sw.js").catch(() => {
            el("caps").textContent += " Offline cache unavailable.";
        });
    await launch(true);
}
init().catch((e) => {
    el("mode").textContent = "Offline engine unavailable";
    state(String(e) + " · Use ofb --help");
});
