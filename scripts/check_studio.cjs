/* End-to-end checks use only the operator's local studio and our own examples. */
const { chromium } = require("playwright");
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const [url, directory] = process.argv.slice(2);
const origin = new URL(url).origin;
assert.equal(new URL(url).hostname, "127.0.0.1");
fs.mkdirSync(directory, { recursive: true });
async function check() {
    const browser = await chromium.launch({
        executablePath: process.env.CHROMIUM_PATH,
    });
    try {
        const p = await browser.newPage({
            viewport: { width: 1380, height: 950 },
        });
        p.setDefaultTimeout(45000);
        const errors = [],
            traffic = [];
        p.on("pageerror", (error) => {
            errors.push(String(error));
            console.error(error);
        });
        p.on("request", (request) => traffic.push(request.url()));
        p.on("console", (msg) => {
            if (msg.type() === "error") console.log(msg.text().slice(0, 120));
        });
        await p.goto(url + "studies.html");
        const wait = async (t) =>
            p
                .locator("#state")
                .filter({ hasText: t })
                .waitFor({ timeout: 180000 });
        const diag = () => p.textContent("#diagnostic");
        const screen = async (name) =>
            p.screenshot({
                path: path.join(directory, name + ".png"),
                fullPage: true,
            });
        const prepare = async () => {
            await p.click("#prepare");
            await p.waitForFunction(
                () => !document.getElementById("studio").disabled,
            );
            assert.match(await diag(), /Prepared/);
            await wait(/Ready|Restored/);
        };
        await wait(/Ready|unavailable/);
        assert.match(await p.textContent("#state"), /Ready/);
        assert.match(
            await p.textContent("#studio + details"),
            /40 methods and 28 scenarios/,
        );
        assert(await p.locator(".CodeMirror .cm-keyword").count());
        await screen("editor");
        await p.setViewportSize({ width: 390, height: 844 });
        await screen("mobile");
        assert(
            await p.evaluate(
                () => document.documentElement.scrollWidth <= innerWidth,
            ),
        );
        await p.setViewportSize({ width: 1380, height: 950 });
        await p.check("#accelerate");
        const records = [];
        for (const lang of ["rust", "cpp", "python"]) {
            await p.selectOption("#language", lang);
            await prepare();
            await p.selectOption("#case", "all");
            await p.selectOption("#repeat", "60");
            await wait(/Ready/);
            assert.match(await p.textContent("#plan"), /40,800 evaluations/);
            await p.selectOption("#case", "F34");
            await p.selectOption("#repeat", "1");
            await wait(/Ready/);
            await p.click("#start");
            await wait(/Finished|Interrupted/);
            console.log(lang, await p.textContent("#state"));
            assert.match(await p.textContent("#state"), /Finished/);
            assert.equal(await p.locator("#rows tr").count(), 17);
            assert(await p.isHidden("#share"));
            const saved = p.waitForEvent("download");
            await p.click("#download");
            const file = path.join(directory, lang + ".json");
            await (await saved).saveAs(file);
            const data = JSON.parse(fs.readFileSync(file));
            assert.equal(data.studio.language, lang);
            assert.match(data.candidate, /^[a-f0-9]{64}$/);
            assert.equal(data.studio.review, "unverified");
            assert(data.complete);
            assert.equal(data.records.length, 1);
            assert.deepEqual(data.records[0].failures, []);
            assert.equal(
                data.records[0].methods.at(-1),
                lang === "python" ? "Python-v1" : "Wasm-v1",
            );
            assert(Number.isFinite(data.records[0].scores.post[16]));
            assert(
                !JSON.stringify(data).includes("fn step") &&
                    !JSON.stringify(data).includes("def step"),
            );
            const download = p.waitForEvent("download");
            await p.click("#save-review");
            const receipt = path.join(directory, lang + "-review.json");
            await (await download).saveAs(receipt);
            const review = JSON.parse(fs.readFileSync(receipt));
            assert.deepEqual(
                review.records[0].post.rmse_mhz,
                data.records[0].scores.post,
            );
            assert.equal(review.records[0].post.shared_samples, 5000);
            assert(!JSON.stringify(review).includes('"plot"'));
            records.push(data.records[0]);
            if (lang === "python") await screen("completed");
        }
        for (const record of records) {
            assert.equal(record.input_sha256, records[0].input_sha256);
            assert.deepEqual(record.scores, records[0].scores);
        }
        await p.selectOption("#language", "rust");
        await prepare();
        assert.match(await p.textContent("#state"), /Restored/);
        await p.locator(".CodeMirror").click();
        await p.keyboard.press("Control+a");
        await p.keyboard.type("broken rust");
        assert(
            (await p.isDisabled("#download")) && (await p.isDisabled("#start")),
        );
        assert(await p.isHidden("#save-review"));
        await p.click("#prepare");
        await p.waitForFunction(
            () => !document.getElementById("studio").disabled,
        );
        assert.match(await diag(), /error/i);
        assert(await p.isDisabled("#start"));
        await p.click("#detach");
        await wait("Ready");
        assert.match(await p.textContent("#plan"), /16 evaluations/);
        assert.deepEqual(errors, []);
        assert(
            traffic.every(
                (value) =>
                    value.startsWith(origin + "/") ||
                    value.startsWith("blob:" + origin + "/"),
            ),
        );
        console.log(
            "PASS F34 × 17, three languages, 40,800 plan, same scores, resume, bad build, no external requests",
        );
    } finally {
        await browser.close();
    }
}
check().catch((error) => {
    console.error(error);
    process.exitCode = 1;
});
