// Each job constructs a fresh state. No user module receives an input buffer.
let ready, wasm;
function signal(scenario, id) {
    const v = new Float64Array(8001),
        ref = new Float64Array(8001);
    let state = 241000 + id;
    function random() {
        state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
        return state / 4294967296;
    }
    const phase = random() * Math.PI * 2;
    for (let i = 0; i < v.length; i++) {
        const t = (i - 3000) / 10000,
            p = Math.max(0, t),
            r = scenario === "ramp" ? -2 : 0;
        ref[i] = 60 + r * p;
        v[i] =
            (i >= 3000 && scenario === "sag" ? 0.75 : 1) *
                Math.cos(
                    phase +
                        Math.PI * 2 * (60 * t + 0.5 * r * p * p) +
                        (i >= 3000 && scenario === "jump" ? Math.PI / 4 : 0),
                ) +
            0.002 * (random() - 0.5);
    }
    return { v, ref };
}
async function run({ module, id, scenario, bytes, spec, copy }) {
    if (!wasm) {
        if (WebAssembly.Module.imports(module).length)
            throw Error("Unexpected imports");
        wasm = (await WebAssembly.instantiate(module)).exports;
        wasm._initialize();
        if (
            wasm.ofb_stream_version() !== 2 ||
            wasm.memory.buffer.byteLength !== 4194304
        )
            throw Error("Unsupported ABI");
    }
    const { v, ref } = copy || signal(scenario, id),
        n = v.length;
    const base = wasm.ofb_wire(),
        src = base + 256,
        y = src + 8 * n,
        time = y + 8 * n,
        valid = time + 8 * n,
        code = valid + n;
    const memory = wasm.memory.buffer;
    new Float64Array(memory, src, n).set(v);
    const series = [],
        updates = [];
    for (const method of [1, 2]) {
        if (
            wasm.ofb_stream_init(base, 256, method, -0.3) ||
            wasm.ofb_stream_push(base, 256, src, n, y, time, valid, code)
        )
            throw Error("Invalid stream");
        const hz = new Float64Array(memory, y, n).slice(),
            mask = new Uint8Array(memory, valid, n),
            decisions = new Uint8Array(memory, code, n),
            clock = new Float64Array(memory, time, n);
        for (let i = 0; i < n; i++) {
            if (
                clock[i] !== i / 10000 - 0.3 ||
                mask[i] > 1 ||
                decisions[i] > 4 ||
                !Number.isFinite(hz[i])
            )
                throw Error("Clock or mask mismatch");
            if (!mask[i]) hz[i] = NaN;
        }
        updates.push(
            decisions.subarray(3001).reduce((n, v) => n + Number(v === 1), 0),
        );
        series.push(hz);
    }
    if (spec)
        series.push(
            Float64Array.from(v, (_, i) => (i < spec.delay ? NaN : spec.hz)),
        );
    if (bytes) {
        if (!ready) {
            importScripts("CANDIDATE_FILE");
            ready = true;
        }
        const candidate = await createCandidate(bytes);
        candidate.reset();
        const hz = new Float64Array(n);
        for (let i = 0; i < n; i++) {
            hz[i] = candidate.step(v[i], i / 10000 - 0.3);
            if (
                !Number.isNaN(hz[i]) &&
                (!Number.isFinite(hz[i]) || Math.abs(hz[i]) > 1e6)
            )
                throw Error("Invalid candidate output");
        }
        series.push(hz);
    }
    self.postMessage(
        { id, v, ref, series, updates },
        [v, ref, ...series].map((x) => x.buffer),
    );
}
self.onmessage = ({ data }) =>
    run(data).catch((e) => self.postMessage({ error: String(e) }));
