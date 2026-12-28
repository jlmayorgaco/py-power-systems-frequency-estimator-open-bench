/* Run only the distributed tutorial and synthetic negative controls on a static origin. */
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const [url, dir] = process.argv.slice(2);
assert.equal(new URL(url).hostname, "127.0.0.1");
fs.mkdirSync(dir, { recursive: true });
(async () => {
    const browser = await chromium.launch({
        executablePath: process.env.CHROMIUM_PATH,
    });
    try {
        const ctx = await browser.newContext({
            viewport: { width: 1300, height: 920 },
        });
        const p = await ctx.newPage(),
            requests = [],
            errors = [];
        ctx.on("request", (r) => requests.push([r.method(), r.url()]));
        p.on("pageerror", (e) => {
            console.error(e);
            errors.push(String(e));
        });
        p.on("console", (m) => {
            if (m.type() === "error") console.log(m.text().slice(0, 220));
        });
        p.setDefaultTimeout(45000);
        const state = () => p.textContent("#state");
        const wait = (text) =>
            p
                .locator("#state")
                .filter({ hasText: text })
                .waitFor({ timeout: 150000 });
        const prepare = async () => {
            await p.click("#prepare");
            await p.waitForFunction(
                () => !document.getElementById("studio").disabled,
            );
            const status = await p.textContent("#diagnostic");
            console.log(status.slice(-400));
            assert.match(status, /Prepared/);
            await wait(/Ready|Restored/);
        };
        const save = async (id, name) => {
            const event = p.waitForEvent("download");
            await p.click(id);
            const file = path.join(dir, name + ".json");
            await (await event).saveAs(file);
            return JSON.parse(fs.readFileSync(file, "utf8"));
        };
        const run = async () => {
            await p.click("#start");
            await wait(/Finished|Interrupted/);
            console.log(await state());
            assert.match(await state(), /Finished/);
            assert.equal(await p.locator("#rows tr").count(), 17);
            assert(await p.isHidden("#share"));
        };
        await p.goto(url + "studies.html#studio");
        await wait(/Ready|unavailable/);
        assert.match(await state(), /Ready/);
        assert.equal(await p.inputValue("#language"), "python");
        await p.locator('a[href="studies.html#registry"]').first().click();
        await p.locator("#title").filter({ hasText: "Estimator catalog" }).waitFor();
        await p.locator('a[href="studies.html#studio"]').first().click();
        await p.locator("#title").filter({ hasText: "Method studio" }).waitFor();
        await p.evaluate(() => history.back());
        await p.locator("#title").filter({ hasText: "Estimator catalog" }).waitFor();
        await p.evaluate(() => history.forward());
        await p.locator("#title").filter({ hasText: "Method studio" }).waitFor();
        await p.locator('a[href="studies.html#registry"]').first().click();
        await p.locator("#title").filter({ hasText: "Estimator catalog" }).waitFor();
        await p.evaluate(() => history.back());
        await p.locator("#title").filter({ hasText: "Method studio" }).waitFor();
        // A changed source is private in this tab until the user explicitly
        // saves it or discards it. Cancelling keeps both text and selection.
        await p.locator(".CodeMirror").click();
        await p.keyboard.press("Control+End");
        await p.keyboard.type("\n# ticket373 python draft");
        assert.match(await p.locator(".CodeMirror").innerText(), /ticket373 python draft/);
        await p.keyboard.press("Shift+Home");
        assert.match(
            await p.locator(".CodeMirror").evaluate((el) => el.CodeMirror.getSelection()),
            /ticket373 python draft/,
        );
        await p.evaluate(() => history.back());
        await p.locator(".studio-leave").waitFor();
        await p.locator('[data-leave="cancel"]').click();
        assert.match(new URL(p.url()).hash, /studio/);
        await p.evaluate(() => history.forward());
        await p.locator(".studio-leave").waitFor();
        await p.locator('[data-leave="cancel"]').click();
        assert.match(new URL(p.url()).hash, /studio/);
        const catalogLink = p.locator('a[href="studies.html#registry"]').first();
        await catalogLink.click();
        assert(await p.locator(".studio-leave").isVisible());
        await p.locator('[data-leave="cancel"]').click();
        assert.match(await p.locator(".CodeMirror").innerText(), /ticket373 python draft/);
        assert.match(await p.textContent("#diagnostic"), /Draft changed/);
        assert.match(
            await p.locator(".CodeMirror").evaluate((el) => el.CodeMirror.getSelection()),
            /ticket373 python draft/,
        );
        const sourceDownload = p.waitForEvent("download");
        await catalogLink.click();
        await p.locator('[data-leave="save:python"]').click();
        assert(await p.locator(".studio-leave").isVisible());
        assert.match(new URL(p.url()).hash, /studio/);
        await p.locator('[data-leave="continue"]').click();
        const savedSource = path.join(dir, "ticket373-python.py");
        await (await sourceDownload).saveAs(savedSource);
        assert.match(fs.readFileSync(savedSource, "utf8"), /ticket373 python draft/);
        await p.locator("#title").filter({ hasText: "Estimator catalog" }).waitFor();
        assert.equal(await p.textContent("#title"), "Estimator catalog");
        await p.goBack();
        await p.locator("#language").waitFor();
        await p.selectOption("#language", "cpp");
        await p.locator(".CodeMirror").click();
        await p.keyboard.press("Control+End");
        await p.keyboard.type("\n// ticket373 cpp draft");
        assert.match(await p.locator(".CodeMirror").innerText(), /ticket373 cpp draft/);
        await p.locator('a[href="studies.html#registry"]').first().click();
        await p.locator('[data-leave="cancel"]').click();
        assert.match(await p.locator(".CodeMirror").innerText(), /ticket373 cpp draft/);
        await p.locator('a[href="studies.html#registry"]').first().click();
        await p.locator('[data-leave="discard"]').click();
        await p.locator("#title").filter({ hasText: "Estimator catalog" }).waitFor();
        assert.equal(await p.textContent("#title"), "Estimator catalog");
        await p.goto(url + "studies.html#studio");
        await wait(/Ready/);
        await p.check("#accelerate");
        await prepare();
        await p.selectOption("#case", "all");
        await p.selectOption("#repeat", "60");
        await wait("Ready");
        assert.match(await p.textContent("#plan"), /40,800 evaluations/);
        await p.selectOption("#case", "F34");
        await p.selectOption("#repeat", "1");
        await wait("Ready");
        await p.screenshot({
            path: path.join(dir, "editor.png"),
            fullPage: true,
        });
        await run();
        const data = await save("#download", "full");
        assert.equal(data.protocol, "studio-web-v1");
        assert.deepEqual(data.records[0].failures, []);
        assert(Number.isFinite(data.records[0].scores.post[16]));
        const review = await save("#save-review", "review");
        assert(!JSON.stringify(review).includes("def step"));
        assert.deepEqual(
            review.records[0].post.rmse_mhz,
            data.records[0].scores.post,
        );
        await p.evaluate(() => navigator.serviceWorker.ready.then(() => true));
        // Interrupt a fresh Python campaign and return to the saved single block.
        await p.selectOption("#repeat", "10");
        await wait("Ready");
        await p.click("#start");
        await p.click("#stop");
        await wait("Cancelled");
        assert(await p.isHidden("#save-review"));
        await p.selectOption("#repeat", "1");
        await wait("Restored");
        await p.selectOption("#language", "cpp");
        await prepare();
        await run();
        const cpp = await save("#download", "cpp");
        assert.equal(cpp.studio.language, "cpp");
        assert.deepEqual(cpp.records[0].scores, data.records[0].scores);
        await save("#save-review", "cpp-review");
        await p.selectOption("#language", "rust");
        await prepare();
        await run();
        const rust = await save("#download", "rust");
        assert.equal(rust.studio.language, "rust");
        assert.deepEqual(rust.records[0].scores, data.records[0].scores);
        await save("#save-review", "rust-review");
        // Reserve a multi-worker queue, then cancel before the first result.
        await p.selectOption("#repeat", "10");
        await p.selectOption("#slots", "2");
        await wait("Ready");
        await p.click("#start");
        await p.click("#stop");
        await wait("Cancelled");
        assert(await p.isHidden("#save-review"));
        await p.selectOption("#repeat", "1");
        await p.selectOption("#slots", "1");
        await wait("Restored");
        await ctx.setOffline(true);
        await p.selectOption("#language", "cpp");
        await prepare();
        assert.match(await state(), /Restored/);
        await p.setViewportSize({ width: 390, height: 850 });
        await p.reload();
        await wait("Ready");
        await p.check("#accelerate");
        await prepare();
        assert.match(await state(), /Restored/);
        assert(
            await p.evaluate(
                () => document.documentElement.scrollWidth <= innerWidth,
            ),
        );
        await p.screenshot({
            path: path.join(dir, "mobile.png"),
            fullPage: true,
        });
        await p.selectOption("#case", "F32");
        await wait("Ready");
        await run();
        const again = await save("#download", "offline");
        assert.equal(again.records[0].case, "F32");
        assert.deepEqual(again.records[0].failures, []);
        await p.locator(".CodeMirror").click();
        await p.keyboard.press("Control+a");
        await p.keyboard.type("def broken(");
        assert(await p.isDisabled("#start"));
        assert(await p.isHidden("#save-review"));
        await p.click("#prepare");
        await p.waitForFunction(
            () => !document.getElementById("studio").disabled,
        );
        assert.match(await p.textContent("#diagnostic"), /SyntaxError/);
        assert(await p.isDisabled("#start"));
        await p.locator(".CodeMirror").click();
        await p.keyboard.press("Control+a");
        await p.keyboard.type("v=1");
        await p.click("#prepare");
        await p.waitForFunction(
            () => !document.getElementById("studio").disabled,
        );
        assert.match(await p.textContent("#diagnostic"), /Define reset/);
        assert(await p.isDisabled("#start"));
        // Compilable source can still produce an invalid value on the first
        // sample. It must never be presented as a complete or exportable run.
        await p.locator(".CodeMirror").click();
        await p.keyboard.press("Control+a");
        await p.keyboard.insertText(
            "def reset(): pass\ndef step(v, t): return float('inf')\n",
        );
        await prepare();
        await p.click("#start");
        await wait(/Interrupted|Finished/);
        assert.match(await state(), /^Interrupted/);
        assert.match(await state(), /Return a frequency in Hz/);
        assert(await p.isDisabled("#download"));
        assert(await p.isHidden("#save-review"));
        assert.deepEqual(errors, []);
        const unexpected = requests.filter(
            ([method, u]) => method !== "GET" || !u.startsWith(url),
        );
        assert.deepEqual(unexpected, []);
        // Force a corrupted LLVM response before the service worker can intervene.
        const other = await browser.newContext({ serviceWorkers: "block" });
        const negative = await other.newPage();
        await other.route("**/llvm.core4.*.wasm", async (route) =>
            route.fulfill({
                body: Buffer.from([0]),
                contentType: "application/wasm",
            }),
        );
        // The HTML shell must not promise readiness while the deferred study script loads.
        let resume;
        const gate = new Promise((resolve) => {
            resume = resolve;
        });
        await other.route("**/studies.*.js", async (route) => {
            await gate;
            await route.continue();
        });
        await negative.goto(url + "studies.html#registry", {
            waitUntil: "commit",
        });
        await negative
            .locator("#state")
            .filter({ hasText: "Loading" })
            .waitFor();
        assert(await negative.isDisabled("#start"));
        resume();
        await negative.locator("#state").filter({ hasText: "Ready" }).waitFor();
        assert.equal(await negative.textContent("#title"), "Estimator catalog");
        await negative.goto(url + "studies.html#studio");
        await negative.locator("#language").selectOption("cpp");
        await negative.click("#prepare");
        await negative
            .locator("#diagnostic")
            .filter({ hasText: /Invalid compiler artifact/ })
            .waitFor({ timeout: 45000 });
        assert(await negative.isDisabled("#start"));
        await other.close();
        console.log(
            "PASS fresh F34, restored offline, new offline F32, invalid source, export.",
            requests.length,
            "same-origin GETs",
        );
    } finally {
        await browser.close();
    }
})().catch((e) => {
    console.error(e);
    process.exitCode = 1;
});
