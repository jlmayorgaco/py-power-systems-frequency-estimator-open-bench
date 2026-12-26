"use strict";
const fs = require("node:fs");
const http = require("node:http");

// This function is serialized into each browser. It has no host closures.
async function runModule({
    module64,
    input64,
    origin,
    method,
    expectedDigest,
    actualDigest,
}) {
    const decode = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
    const bytes = decode(module64),
        input = decode(input64);
    const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
    const computedDigest = Array.from(hash, (b) =>
        b.toString(16).padStart(2, "0"),
    ).join("");
    if (computedDigest !== actualDigest || expectedDigest !== actualDigest)
        throw Error("Stale module digest");
    if (
        input.byteLength % 8 ||
        input.byteLength / 8 === 0 ||
        input.byteLength / 8 > 65536 ||
        !Number.isFinite(origin) ||
        ![1, 2].includes(method)
    )
        throw Error("Invalid dimensions or semantic inputs");
    const v = new Float64Array(input.buffer),
        n = v.length;
    const begin = performance.now();
    const mod = await WebAssembly.compile(bytes);
    if (WebAssembly.Module.imports(mod).length)
        throw Error("Imports forbidden");
    const w = (await WebAssembly.instantiate(mod)).exports;
    w._initialize();
    if (w.ofb_stream_version() !== 2 || w.memory.buffer.byteLength !== 4194304)
        throw Error("Incompatible ABI");
    const cold = performance.now() - begin;
    const base = w.ofb_wire(),
        src = base + 256;
    const y = src + 8 * n,
        t = y + 8 * n,
        valid = t + 8 * n,
        codes = valid + n;
    const mem = w.memory.buffer;
    if (codes + n > mem.byteLength) throw Error("Wire overflow");
    const copyStart = performance.now();
    new Float64Array(mem, src, n).set(v);
    const copy = performance.now() - copyStart;
    function init() {
        if (w.ofb_stream_init(base, 256, method, origin))
            throw Error("Init failed");
    }
    if (w.ofb_stream_push(base, 256, src, 1, y, t, valid, codes) !== 2)
        throw Error("State guard");
    function push(offset, size) {
        const status = w.ofb_stream_push(
            base,
            256,
            src + 8 * offset,
            size,
            y + 8 * offset,
            t + 8 * offset,
            valid + offset,
            codes + offset,
        );
        if (status) throw Error("Push failed: " + status);
    }
    function snapshot() {
        return [
            new Float64Array(mem, t, n).slice(),
            new Float64Array(mem, y, n).slice(),
            new Uint8Array(mem, valid, n).slice(),
            new Uint8Array(mem, codes, n).slice(),
        ];
    }
    init();
    push(0, n);
    const result = snapshot();
    init();
    const split = Math.min(37, n);
    push(0, split);
    push(split, n - split);
    const chunked = snapshot();
    for (let k = 0; k < 4; k++)
        for (let i = 0; i < n; i++)
            if (!Object.is(result[k][i], chunked[k][i]))
                throw Error("Reset/chunk mismatch");
    init();
    if (w.ofb_stream_push(base, 256, src, 65537, y, t, valid, codes) !== 1)
        throw Error("Dimension guard");
    const old = new Float64Array(mem, src, n)[0];
    new Float64Array(mem, src, n)[0] = NaN;
    if (w.ofb_stream_push(base, 256, src, n, y, t, valid, codes) !== 3)
        throw Error("Input guard");
    new Float64Array(mem, src, n)[0] = old;
    push(0, n);
    for (let k = 0; k < 4; k++) {
        const now = snapshot()[k];
        for (let i = 0; i < n; i++)
            if (!Object.is(result[k][i], now[i]))
                throw Error("Failed push changed state");
    }
    const start = performance.now();
    for (let j = 0; j < 10; j++) {
        init();
        push(0, n);
    }
    const warm = performance.now() - start;
    function encode(a) {
        const b = new Uint8Array(a.buffer, a.byteOffset, a.byteLength);
        let s = "";
        for (let i = 0; i < b.length; i++) s += String.fromCharCode(b[i]);
        return btoa(s);
    }
    return {
        arrays: result.map(encode),
        cold_ms: cold,
        copy_ms: copy,
        warm_ms: warm,
        warm_samples: n * 10,
        linear_memory_bytes: mem.byteLength,
    };
}

async function main() {
    const job = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
    const runtime = process.argv[3];
    const single = process.argv[4] === "single";
    if (
        !Array.isArray(job) ||
        !job.length ||
        (!single && job.length !== 16) ||
        new Set(job.map((j) => `${j.method}:${j.module64}:${j.input64}`))
            .size !== job.length
    )
        throw Error(
            job.length === 0
                ? "Nonempty parity jobs required"
                : "Expected complete unique 16-job parity matrix",
        );
    if (!["node", "chromium", "firefox"].includes(runtime))
        throw Error("Unsupported runtime");
    let browser, page, server;
    if (runtime !== "node") {
        const playwright = require(process.env.PLAYWRIGHT_PATH || "playwright");
        browser = await playwright[runtime].launch({
            headless: true,
            executablePath:
                process.env[
                    "PARITY_" + runtime.toUpperCase() + "_EXECUTABLE"
                ] || undefined,
        });
        page = await browser.newPage();
        server = http.createServer((req, res) => {
            res.writeHead(200, { "content-type": "text/html" });
            res.end("<!doctype html><title>parity harness</title>");
        });
        await new Promise((resolve, reject) =>
            server.listen(0, "127.0.0.1", (e) => (e ? reject(e) : resolve())),
        );
        await page.goto(`http://127.0.0.1:${server.address().port}/`);
    }
    try {
        // Run digest and semantic negatives in each execution engine.
        if (!single) {
            const evaluate = (item) =>
                page ? page.evaluate(runModule, item) : runModule(item);
            try {
                await evaluate({ ...job[0], actualDigest: "stale" });
                throw Error("Stale accepted");
            } catch (e) {
                if (!String(e.message || e).includes("Stale module digest"))
                    throw e;
            }
            const badBytes = Uint8Array.from(atob("AAAA"), (c) =>
                c.charCodeAt(0),
            );
            const badHash = Array.from(
                new Uint8Array(await crypto.subtle.digest("SHA-256", badBytes)),
                (b) => b.toString(16).padStart(2, "0"),
            ).join("");
            try {
                await evaluate({
                    ...job[0],
                    module64: "AAAA",
                    expectedDigest: badHash,
                    actualDigest: badHash,
                });
                throw Error("Corruption accepted");
            } catch (e) {
                if (e.message === "Corruption accepted") throw e;
            }
        }
        const results = [];
        for (const item of single ? job.slice(0, 1) : job) {
            const r = page
                ? await page.evaluate(runModule, item)
                : await runModule(item);
            r.runtime_version = browser ? browser.version() : process.version;
            if (!browser) r.process_rss_bytes = process.memoryUsage().rss;
            results.push(r);
        }
        process.stdout.write(JSON.stringify(results));
    } finally {
        if (browser) await browser.close();
        if (server) await new Promise((resolve) => server.close(resolve));
    }
}
if (require.main === module)
    main().catch((e) => {
        console.error(e);
        process.exitCode = 1;
    });
module.exports = { runModule };
