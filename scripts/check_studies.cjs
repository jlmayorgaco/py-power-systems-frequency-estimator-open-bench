/* Browser release checks. Never open a real submission or transfer results. */
const { chromium, firefox } = require(
    process.env.PLAYWRIGHT_PATH || "playwright",
);
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const [url, folder, selected = "both"] = process.argv.slice(2);
fs.mkdirSync(folder, { recursive: true });
async function check(engine, executablePath) {
    const browser = await engine.launch({ executablePath });
    const name = engine.name();
    try {
        const ctx = await browser.newContext({
            viewport: { width: 1280, height: 970 },
        });
        const errors = [],
            traffic = [];
        ctx.on("request", (r) => traffic.push([r.method(), r.url()]));
        const p = await ctx.newPage();
        p.setDefaultTimeout(30000);
        p.on("pageerror", (e) => errors.push(String(e)));
        p.on("console", (x) => {
            if (x.type() === "error") errors.push(x.text());
        });
        await p.addInitScript(() => {
            window.open = (url) => {
                window.preview = url;
                return null;
            };
        });
        const wait = (text, timeout = 30000) =>
            p.locator("#state").filter({ hasText: text }).waitFor({ timeout });
        const image = (label) =>
            p.screenshot({
                path: path.join(folder, name + "-" + label + ".png"),
                fullPage: true,
            });
        const share = async (label) => {
            await p.locator("#share summary").click();
            assert(await p.isDisabled("#submit"));
            await p.check("#consent");
            await p.click("#submit");
            const draft = new URL(await p.evaluate(() => window.preview));
            assert.equal(draft.origin, "https://github.com");
            assert.equal(draft.searchParams.get("template"), "lab_result.md");
            const body = draft.searchParams.get("body");
            assert.equal(
                body.includes("unverified") && !body.includes('"samples"'),
                true,
            );
            const report = JSON.parse(await p.textContent("#summary"));
            assert.equal(report.scope, "one-condition");
            assert.equal(report.status, "unverified");
            assert.equal(report.failed_evaluations, 0);
            assert(body.includes(JSON.stringify(report, null, 2)));
            fs.writeFileSync(
                path.join(folder, name + "-" + label + ".md"),
                body,
            );
            assert(await p.isDisabled("#submit"));
        };
        await p.goto(url);
        await wait("Preview");
        assert.match(await p.title(), /Frequency lab/);
        await p.evaluate(() => navigator.serviceWorker.ready.then(() => true));
        await p.selectOption("#blocks", "1");
        await p.click("#run");
        await wait("Complete");
        await share("quick");
        await p.locator(".protocols a").nth(2).click();
        await wait("Ready");
        assert.equal(await p.textContent("h1"), "Estimator catalog");
        await p.click("#start");
        await wait(/Finished|Interrupted/, 150000);
        assert.match(await p.textContent("#state"), /Finished/);
        assert.equal(await p.locator("#rows tr").count(), 2);
        await image("catalog");
        await share("registry");
        await p.reload();
        await wait("Restored locally");
        await p.setViewportSize({ width: 375, height: 812 });
        await image("mobile");
        assert(
            await p.evaluate(
                () => document.documentElement.scrollWidth <= innerWidth,
            ),
        );
        await p.selectOption("#repeat", "10");
        await wait("Ready");
        await p.click("#start");
        await p.click("#stop");
        await wait("Cancelled");
        assert(await p.isHidden("#share"));
        await p.evaluate(() => navigator.serviceWorker.ready.then(() => true));
        await ctx.setOffline(true);
        await p.reload();
        await p.selectOption("#repeat", "1");
        await wait("Restored locally");
        await p.selectOption("#repeat", "10");
        await wait("Ready");
        await p.click("#start");
        await wait(/Finished|Interrupted/, 240000);
        assert.match(await p.textContent("#state"), /Finished/);
        assert.match(await p.textContent("#support"), /1 distinct input/);
        await ctx.setOffline(false);
        await p.setViewportSize({ width: 1280, height: 970 });
        await p.locator(".protocols a").nth(1).click();
        await wait("Ready");
        assert.equal(await p.textContent("h1"), "Paired study");
        await p.selectOption("#case", "all");
        await p.selectOption("#repeat", "60");
        await wait("Ready");
        assert.match(await p.textContent("#plan"), /38,400 evaluations/);
        await p.selectOption("#repeat", "1");
        await p.selectOption("#case", "F34");
        await wait("Ready");
        if (process.env.SKIP_LONG_PANEL !== "1") {
            await p.click("#start");
            await wait(/Finished|Interrupted/, 895000);
            assert.match(await p.textContent("#state"), /Finished/);
            assert.equal(await p.locator("#rows tr").count(), 16);
            await image("panel");
            await share("panel");
            const pending = p.waitForEvent("download");
            await p.click("#download");
            const file = path.join(folder, name + "-panel.json");
            await (await pending).saveAs(file);
            const result = JSON.parse(fs.readFileSync(file));
            assert(result.complete);
            assert.deepEqual(result.records[0].failures, []);
            assert.equal(result.records[0].scores.post.length, 16);
            await p.evaluate(() =>
                navigator.serviceWorker.ready.then(() => true),
            );
            await ctx.setOffline(true);
            await p.reload();
            await p.selectOption("#repeat", "1");
            await wait("Restored locally");
            await p.selectOption("#trace", "pll");
            await ctx.setOffline(false);
            await p.check("#accelerate");
            await wait("Ready");
            assert(await p.isHidden("#share"));
            await p.click("#start");
            await wait(/Finished|Interrupted/, 895000);
            assert.match(await p.textContent("#state"), /Finished/);
            assert(await p.isHidden("#share"));
            const download = p.waitForEvent("download");
            await p.click("#download");
            const accelerated = path.join(folder, name + "-fast.json");
            await (await download).saveAs(accelerated);
            const comparison = JSON.parse(fs.readFileSync(accelerated));
            assert.match(comparison.kernel, /^[0-9a-f]{64}$/);
            assert.match(comparison.subspace, /^[0-9a-f]{64}$/);
            assert(comparison.complete);
            const row = comparison.records[0],
                reference = result.records[0];
            assert.equal(row.input_sha256, reference.input_sha256);
            assert.deepEqual(row.failures, []);
            for (const key of [
                "onset",
                "post",
                "late",
                "post_shared",
                "post_coverage",
            ]) {
                assert.equal(row.scores[key].length, 16);
                row.scores[key].forEach((x, i) => {
                    const y = reference.scores[key][i];
                    if (key.includes("_") || x === null || y === null)
                        assert.equal(x, y);
                    else
                        assert(
                            Math.abs(x - y) <= 1e-5 + 1e-10 * Math.abs(y),
                            key + " " + i,
                        );
                });
            }
            await p.uncheck("#accelerate");
            await wait("Restored locally");
            assert(await p.isVisible("#share"));
            if (process.env.TUTORIAL) {
                const attach = async () => {
                    await p.click("#add-method summary");
                    await p.setInputFiles("#custom", process.env.TUTORIAL);
                    await p
                        .locator("#plan")
                        .filter({ hasText: "17 methods" })
                        .waitFor();
                };
                await attach();
                await wait("Ready");
                await p.click("#start");
                await wait(/Finished|Interrupted/, 895000);
                assert.match(await p.textContent("#state"), /Finished/);
                assert.equal(await p.locator("#rows tr").count(), 17);
                await p.selectOption("#trace", "Wasm-v1");
                await share("custom");
                const summary = JSON.parse(await p.textContent("#summary"));
                assert.equal(summary.method, "Wasm-v1");
                assert.match(summary.candidate, /^[a-f0-9]{64}$/);
                await p.reload();
                await wait("Restored locally");
                await attach();
                await wait("Restored locally");
                assert.equal(await p.locator("#rows tr").count(), 17);
                await p.setInputFiles("#custom", {
                    name: "oversize.wasm",
                    mimeType: "application/wasm",
                    buffer: Buffer.alloc(65537),
                });
                await wait("Choose a Wasm");
                await p.evaluate(() =>
                    window.dispatchEvent(new Event("resize")),
                );
                assert(await p.isHidden("#preview"));
                assert(await p.isHidden("#share"));
                assert(await p.isDisabled("#download"));
                await p.click("#remove-custom");
                await wait("Restored locally");
                assert.equal(await p.locator("#rows tr").count(), 16);
            }
        }
        assert.deepEqual(errors, []);
        assert(
            traffic.every(
                ([method, resource]) =>
                    method === "GET" &&
                    resource.startsWith(url) &&
                    !resource.includes("?"),
            ),
        );
        fs.writeFileSync(
            path.join(folder, name + "-requests.json"),
            JSON.stringify(traffic),
        );
        console.log(name, "passed", traffic.length, "same-origin GETs");
    } finally {
        await browser.close();
    }
}
(async () => {
    for (const [engine, exe] of [
        [chromium, process.env.CHROMIUM_PATH],
        [firefox, process.env.FIREFOX_PATH],
    ])
        if (selected === "both" || selected === engine.name())
            await check(engine, exe);
})().catch((error) => {
    console.error(error);
    process.exitCode = 1;
});
