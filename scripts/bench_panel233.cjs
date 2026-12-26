/* Drive both distributor-built Wasm modules on exactly the same P03 frames as native. */
const fs = require("node:fs");
const path = require("node:path");
const { createHash } = require("node:crypto");
const assert = require("node:assert/strict");
const { chromium, firefox } = require(
    process.env.PLAYWRIGHT_PATH || "playwright",
);
const [folder, modules, engine = "chromium"] = process.argv.slice(2);
const read = (root, file) => fs.readFileSync(path.join(root, file));
const sha = (bytes) => createHash("sha256").update(bytes).digest("hex");
async function main() {
    const rawManifest = read(folder, "filters.json");
    const manifest = JSON.parse(rawManifest);
    assert.equal(manifest.schema, "paired-filters-233-v1");
    assert.equal(manifest.blocks, 60);
    assert.equal(manifest.samples, 8001);
    assert.equal(manifest.atol, 1e-8);
    assert.equal(manifest.rtol, 1e-10);
    assert.deepEqual(
        manifest.cases,
        Array.from(
            { length: 40 },
            (_, n) => "F" + String(n + 1).padStart(2, "0"),
        ),
    );
    assert.equal(Object.keys(manifest.files).length, 60);
    assert.deepEqual(manifest.methods, ["ipdft", "tft"]);
    const params = read(folder, "coefficients.bin");
    assert.equal(sha(params), manifest.coefficients);
    const binaries = ["panel233-portable.wasm", "panel233.wasm"].map((n) =>
        read(modules, n),
    );
    assert.notEqual(sha(binaries[0]), sha(binaries[1]));
    assert(["chromium", "firefox"].includes(engine));
    const browser = await { chromium, firefox }[engine].launch({
        executablePath: process.env[engine.toUpperCase() + "_PATH"],
    });
    try {
        const p = await browser.newPage();
        const requests = [];
        p.on("request", (r) => requests.push(r.url()));
        await p.setContent('<input type="file">');
        await p.addScriptTag({
            path: path.join(__dirname, "../web/panel/wasm233.js"),
        });
        const init = await p.evaluate(
            async ({ artifacts, cfg }) => {
                function bytes(data) {
                    return Uint8Array.from(atob(data), (ch) =>
                        ch.charCodeAt(0),
                    );
                }
                const started = performance.now();
                window.kernels = await Promise.all(
                    artifacts.map((x) => createPanel233(bytes(x))),
                );
                const c = new Float64Array(bytes(cfg).buffer);
                window.coefficients = [c.subarray(0, 2002), c.subarray(2002)];
                return performance.now() - started;
            },
            {
                artifacts: binaries.map((b) => b.toString("base64")),
                cfg: params.toString("base64"),
            },
        );
        const rows = [];
        const start = performance.now();
        for (let block = 0; block < manifest.blocks; block++) {
            const name = "block-" + String(block).padStart(2, "0") + ".bin";
            const file = read(folder, name);
            assert.equal(file.length, 40 * 3 * 8001 * 8);
            assert.equal(sha(file), manifest.files[name]);
            await p.setInputFiles("input", {
                name,
                mimeType: "application/octet-stream",
                buffer: file,
            });
            const result = await p.evaluate(
                async ({ block, cases }) => {
                    const batch = new Float64Array(
                        await document
                            .querySelector("input")
                            .files[0].arrayBuffer(),
                    );
                    const results = [];
                    for (let i = 0; i < cases.length; i++) {
                        const at = i * 3 * 8001;
                        const v = batch.subarray(at, at + 8001);
                        for (let m = 0; m < 2; m++) {
                            const target = at + (m + 1) * 8001;
                            const row = {
                                case: cases[i],
                                block,
                                method: ["ipdft", "tft"][m],
                            };
                            for (const j of (block + i) % 2 ? [1, 0] : [0, 1]) {
                                const evaluate = kernels[j];
                                if (i === 0 && block === 0)
                                    evaluate(m + 1, v, coefficients[m]);
                                const before = performance.now();
                                const out = evaluate(m + 1, v, coefficients[m]);
                                const ms = performance.now() - before;
                                if (out.length !== 8001)
                                    throw Error("Unexpected length");
                                let max = 0;
                                for (let k = 0; k < out.length; k++) {
                                    const ref = batch[target + k],
                                        delta = Math.abs(out[k] - ref);
                                    if (
                                        !Number.isFinite(delta) ||
                                        delta > 1e-8 + 1e-10 * Math.abs(ref)
                                    ) {
                                        throw Error(
                                            "Out of tolerance " +
                                                JSON.stringify([
                                                    row,
                                                    k,
                                                    j,
                                                    ref,
                                                    out[k],
                                                ]),
                                        );
                                    }
                                    max = Math.max(max, delta);
                                }
                                const key = j ? "simd" : "portable";
                                row[key + "_ms"] = ms;
                                row[key + "_error_hz"] = max;
                            }
                            results.push(row);
                        }
                    }
                    return results;
                },
                { block, cases: manifest.cases },
            );
            rows.push(...result);
            console.log("Verified", block + 1, "blocks");
        }
        assert.deepEqual(requests, []);
        fs.writeFileSync(
            path.join(folder, engine + ".json"),
            JSON.stringify({
                engine,
                version: browser.version(),
                manifest: sha(rawManifest),
                modules: binaries.map(sha),
                setup_ms: init,
                wall_ms: performance.now() - start,
                requests,
                rows,
            }),
            { flag: "wx" },
        );
    } finally {
        await browser.close();
    }
}
main().catch((e) => {
    console.error(e);
    process.exitCode = 1;
});
