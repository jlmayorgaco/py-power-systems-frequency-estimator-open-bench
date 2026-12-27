/* Offline Chromium experiment. Only voltage reaches the estimation workers. */
const fs = require("node:fs");
const path = require("node:path");
const { createHash } = require("node:crypto");
const assert = require("node:assert/strict");
const { chromium } = require(process.env.PLAYWRIGHT_PATH || "playwright");
const [folder, binary, output, jobs = "12"] = process.argv.slice(2);
const sha = (data) => createHash("sha256").update(data).digest("hex");
const read = (file) => fs.readFileSync(path.join(folder, file));
const bytes = fs.readFileSync(binary);
const source = fs.readFileSync(
    path.join(__dirname, "../web/panel/wasm338.js"),
    "utf8",
);
const manifest = read("inputs.json");
const { schema, files, primary, methods, baseline } = JSON.parse(manifest);
const workers = Number(jobs);
assert(Number.isInteger(workers) && workers > 0 && workers <= 16);
assert.equal(schema, "subspace338-v1");
assert.equal(files.length, 60);
assert.deepEqual(methods, ["prony", "koopman", "esprit"]);
assert.deepEqual(
    primary,
    Array.from({ length: 40 }, (_, i) => "F" + String(i + 1).padStart(2, "0")),
);
assert(!fs.existsSync(output));

// This function runs in the dedicated worker, isolated from the grading arrays.
function workerMain() {
    let run;
    onmessage = async ({ data }) => {
        try {
            if (data.module) {
                run = await createSubspace338(data.module);
                postMessage({ ready: true });
                return;
            }
            const results = [];
            for (const name of ["prony", "koopman", "esprit"]) {
                const start = performance.now();
                const { values, flags } = run.stream(name)(data.voltage);
                const ms = performance.now() - start;
                results.push({ values, flags, ms });
            }
            postMessage(
                { results },
                results.flatMap((r) => [r.values.buffer, r.flags.buffer]),
            );
        } catch (error) {
            postMessage({ error: String(error) });
        }
    };
}

async function main() {
    const browser = await chromium.launch({
        executablePath: process.env.CHROMIUM_PATH,
    });
    try {
        const page = await browser.newPage();
        const traffic = [];
        page.on("request", (r) => traffic.push(r.url()));
        await page.setContent('<input type="file">');
        const { init, workerURL } = await page.evaluate(
            async ({ code, binary, workers }) => {
                const start = performance.now();
                const bytes = Uint8Array.from(atob(binary), (s) =>
                    s.charCodeAt(0),
                );
                const url = URL.createObjectURL(
                    new Blob([code], { type: "text/javascript" }),
                );
                window.pool = Array.from(
                    { length: workers },
                    () => new Worker(url),
                );
                window.task = (w, data) =>
                    new Promise((resolve, reject) => {
                        w.onerror = (e) => reject(Error(e.message));
                        w.onmessage = ({ data }) =>
                            data.error
                                ? reject(Error(data.error))
                                : resolve(data);
                        w.postMessage(data);
                    });
                await Promise.all(pool.map((w) => task(w, { module: bytes })));
                URL.revokeObjectURL(url);
                return { init: performance.now() - start, workerURL: url };
            },
            {
                code: source + "\n(" + workerMain.toString() + ")();",
                binary: bytes.toString("base64"),
                workers,
            },
        );
        // Playwright surfaces the in-memory Blob URL used to spawn each
        // Worker as a request. Only this exact, locally created URL is valid.
        const checkTraffic = () => {
            assert(workerURL.startsWith("blob:"));
            assert(
                traffic.every((url) => url === workerURL),
                "Unexpected network request",
            );
        };
        checkTraffic();
        const start = performance.now();
        const rows = [];
        for (const [block, batch] of files.entries()) {
            assert.equal(batch.block, block);
            assert.deepEqual(
                batch.records.map((r) => r.case),
                [...primary, "N01", "N02", "N03", "H01", "H02"],
            );
            const name = "block-" + String(block).padStart(2, "0") + ".bin";
            const buffer = read(name);
            assert.equal(sha(buffer), batch.sha256);
            await page.setInputFiles("input", {
                name,
                mimeType: "application/octet-stream",
                buffer,
            });
            const result = await page.evaluate(
                async ({ records, methods, block }) => {
                    const data = new Float64Array(
                        await document
                            .querySelector("input")
                            .files[0].arrayBuffer(),
                    );
                    let cursor = 0,
                        next = 0;
                    for (const r of records) {
                        r.start = cursor;
                        cursor += 4 * r.n;
                    }
                    if (cursor !== data.length)
                        throw Error("Unexpected block geometry");
                    const out = [];
                    async function processRecord(w) {
                        while (next < records.length) {
                            const r = records[next++];
                            const voltage = data.slice(r.start, r.start + r.n);
                            const { results } = await task(w, { voltage });
                            for (const [
                                i,
                                { values, flags, ms },
                            ] of results.entries()) {
                                if (
                                    values.length !== r.n ||
                                    flags.length !== r.n
                                )
                                    throw Error("Truncated result");
                                const counts = [0, 0, 0, 0, 0];
                                let valid = 0,
                                    changed = 0,
                                    outside = 0,
                                    maxHz = 0,
                                    ratio = 0,
                                    ambiguous = 0;
                                for (let j = 0; j < r.n; j++) {
                                    const actual = values[j],
                                        expected =
                                            data[r.start + (1 + i) * r.n + j];
                                    if (flags[j] > 4)
                                        throw Error("Unknown update flag");
                                    counts[flags[j]]++;
                                    if (flags[j] === 4) ambiguous++;
                                    if (
                                        !Number.isFinite(actual) &&
                                        !Number.isNaN(actual)
                                    )
                                        throw Error("Infinite output");
                                    if (
                                        Number.isNaN(expected) !==
                                        Number.isNaN(actual)
                                    )
                                        changed++;
                                    if (
                                        !Number.isFinite(actual) ||
                                        !Number.isFinite(expected)
                                    )
                                        continue;
                                    valid++;
                                    const err = Math.abs(actual - expected);
                                    const fraction =
                                        err /
                                        (1e-8 + 1e-10 * Math.abs(expected));
                                    maxHz = Math.max(maxHz, err);
                                    ratio = Math.max(ratio, fraction);
                                    if (fraction > 1) outside++;
                                }
                                out.push({
                                    block,
                                    case: r.case,
                                    input: r.input,
                                    method: methods[i],
                                    n: r.n,
                                    valid,
                                    changed,
                                    outside,
                                    maxHz,
                                    ratio,
                                    ambiguous,
                                    counts,
                                    ms,
                                });
                            }
                        }
                    }
                    await Promise.all(pool.map(processRecord));
                    return out;
                },
                { records: batch.records, methods, block },
            );
            assert.equal(result.length, 135);
            checkTraffic();
            // Retain one independently inspectable journal line per block,
            // even if a later browser or file operation fails.
            fs.appendFileSync(
                output + ".jsonl",
                JSON.stringify({ block, result }) + "\n",
                {
                    flag: block ? "a" : "wx",
                },
            );
            rows.push(...result);
            console.log(
                "block",
                block,
                "elapsed s",
                Math.round((performance.now() - start) / 1000),
                "primary deviations",
                result.filter(
                    (r) => primary.includes(r.case) && (r.changed || r.outside),
                ).length,
            );
        }
        const wall_s = (performance.now() - start) / 1000;
        checkTraffic();
        const report = {
            schema,
            baseline,
            manifest: sha(manifest),
            wrapper: sha(source),
            wasm: sha(bytes),
            engine: browser.version(),
            local_worker_requests: traffic.length,
            external_requests: 0,
            workers,
            init_ms: init,
            wall_s,
            rows,
        };
        fs.writeFileSync(output, JSON.stringify(report) + "\n", { flag: "wx" });
        const failures = rows.filter(
            (r) =>
                primary.includes(r.case) &&
                (r.changed || r.outside || !r.valid),
        );
        assert.equal(failures.length, 0, JSON.stringify(failures.slice(0, 3)));
    } finally {
        await browser.close();
    }
}
main().catch((e) => {
    console.error(e);
    process.exitCode = 1;
});
