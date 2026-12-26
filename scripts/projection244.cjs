/* Three separate builds, with shared memory only in the isolated pthread build. */
"use strict";
const fs = require("node:fs");
const http = require("node:http");
const path = require("node:path");
const {chromium} = require(process.env.PLAYWRIGHT_PATH || "playwright");
const directory = path.resolve(process.argv[2]);
const server = http.createServer((req, res) => {
    res.setHeader("Cross-Origin-Opener-Policy", "same-origin");
    res.setHeader("Cross-Origin-Embedder-Policy", "require-corp");
    const file = req.url.slice(1);
    if (!file) {
        res.setHeader("Content-Type", "text/html");
        return res.end("<!doctype html><title>Hankel projection timing</title>");
    }
    if (!/^(?:(?:portable|simd|threaded)\.(?:js|wasm)|data-(?:1|16|128)\.bin)$/.test(file)) {
        res.writeHead(404);
        return res.end();
    }
    const mime = file.endsWith(".wasm") ? "application/wasm"
        : file.endsWith(".js") ? "text/javascript" : "application/octet-stream";
    res.setHeader("Content-Type", mime);
    fs.createReadStream(path.join(directory,file))
        .on("error", () => res.destroy())
        .pipe(res);
});

async function main() {
    await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
    let browser;
    try {
        browser = await chromium.launch({executablePath: process.env.CHROMIUM_PATH});
        const page = await browser.newPage();
        await page.goto("http://127.0.0.1:" + server.address().port);
        const result = await page.evaluate(async () => {
            if (!crossOriginIsolated) throw Error("Requires isolated origin");
            const rows = [], modules = {}, init = {};
            for (const kind of ["portable", "simd", "threaded"]) {
                const start = performance.now();
                await new Promise((resolve, reject) => {
                    const script = document.createElement("script");
                    script.src = kind + ".js";
                    script.onload = resolve;
                    script.onerror = reject;
                    document.head.appendChild(script);
                });
                modules[kind] = await window.createProjection();
                init[kind] = performance.now() - start;
                const shared = modules[kind].HEAPF64.buffer instanceof SharedArrayBuffer;
                if (shared !== (kind === "threaded")) throw Error("Wrong memory mode");
            }
            for (const n of [1, 16, 128]) {
                const data = new Float64Array(await (await fetch("data-"+n+".bin")).arrayBuffer());
                if (data.length !== n * 669) throw Error("Unexpected batch size");
                const input = data.subarray(0,n*333), reference = data.subarray(n*333);
                const output = new Float64Array(reference.length);
                const ptrs = {}, configs = [];
                for (const kind of Object.keys(modules)) {
                    ptrs[kind] = modules[kind]._malloc(data.byteLength);
                    if (!ptrs[kind]) throw Error("Allocation failed");
                    for (const w of kind === "threaded" ? [1,2,4] : [1]) {
                        if (w <= n) configs.push([kind,w]);
                    }
                }
                for (let trial=0; trial<9; trial++) {
                    for (const [backend, workers] of trial%2 ? configs.slice().reverse() : configs) {
                        const m = modules[backend], src = ptrs[backend], dst = src + input.byteLength;
                        m.HEAPF64.fill(NaN,dst/8,dst/8+reference.length);
                        const start = performance.now();
                        m.HEAPF64.set(input,src/8);
                        if (m._project244(src,dst,n,workers)) throw Error("Projection failed");
                        output.set(m.HEAPF64.subarray(dst/8,dst/8+reference.length));
                        const ms = performance.now()-start;
                        for (let i=0; i<output.length; ++i) {
                            if (!Number.isFinite(output[i]) || output[i] !== reference[i])
                                throw Error("Projection parity failure " + [backend,n,i]);
                        }
                        rows.push({batch:n,backend,workers,trial,ms,max_abs:0});
                    }
                }
                for (const kind of Object.keys(modules)) modules[kind]._free(ptrs[kind]);
            }
            return {isolated:crossOriginIsolated,logical_cpus:navigator.hardwareConcurrency,init_ms:init,rows};
        });
        result.version = browser.version();
        fs.writeFileSync(path.join(directory,"browser.json"),JSON.stringify(result,null,2)+"\n");
    } finally {
        if (browser) await browser.close();
        server.close();
    }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
