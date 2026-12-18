// Run against two loopback servers. Only synthetic inputs and local assets are used.
const { chromium, firefox } = require(
    process.env.PLAYWRIGHT_PATH || "playwright",
);
const assert = require("node:assert/strict");
const fs = require("node:fs"),
    path = require("node:path");
const [out, wasm] = process.argv.slice(2);
fs.mkdirSync(out, { recursive: true });
async function check(engine, executablePath, port) {
    const name = engine.name() + "-" + port;
    const browser = await engine.launch({ executablePath });
    const origin = "http://127.0.0.1:" + port;
    try {
        const ctx = await browser.newContext({
            viewport: { width: 1300, height: 1060 },
        });
        const requests = [],
            errors = [];
        ctx.on("request", (r) =>
            requests.push([r.method(), r.url(), r.postData()?.length || 0]),
        );
        const p = await ctx.newPage();
        p.setDefaultTimeout(12000);
        p.on("pageerror", (e) => errors.push(String(e)));
        const wait = (text) =>
            p.locator("#state").filter({ hasText: text }).waitFor();
        const run = async () => {
            await p.click("#run");
            await wait("Complete");
        };
        const save = async (label) => {
            const event = p.waitForEvent("download");
            await p.click("#save");
            const file = path.join(out, name + label + ".json");
            await (await event).saveAs(file);
            return JSON.parse(fs.readFileSync(file));
        };
        await p.goto(origin);
        await wait("Preview");
        assert.equal(
            await p.evaluate(() => crossOriginIsolated),
            port === 8912,
        );
        await p.evaluate(() => navigator.serviceWorker.ready.then(() => true));
        await p.reload();
        await wait("Preview");
        await p.focus("#run");
        await p.keyboard.press("Enter");
        await wait("Complete");
        await p.screenshot({
            fullPage: true,
            path: path.join(out, name + ".png"),
        });
        const result = await save("-60");
        assert.equal(result.trials.length, 60);
        await p.selectOption("#workers", "1");
        await p.selectOption("#blocks", "120");
        await p.click("#run");
        await p.waitForFunction(
            () => document.querySelector("progress").value >= 1,
        );
        await p.evaluate(() => document.querySelector("#cancel").click());
        await wait("Cancelled");
        const partial = await save("-partial");
        assert.equal(partial.complete, false);
        await p.selectOption("#workers", "4");
        await run();
        assert.deepEqual(
            (await save("-120")).trials.slice(0, 60),
            result.trials,
        );
        await p.setViewportSize({ width: 375, height: 812 });
        await p.check("#zoom");
        await p.screenshot({
            fullPage: true,
            path: path.join(out, name + "-mobile.png"),
        });
        assert.equal(
            await p.evaluate(
                () => document.documentElement.scrollWidth <= innerWidth,
            ),
            true,
        );
        await p.locator("summary").first().click();
        await p.selectOption("#blocks", "1");
        await p.selectOption("#kind", "wasm");
        await p.setInputFiles("#file", wasm);
        await run();
        assert.equal((await save("-candidate")).trials[0].samples.length, 3);
        await p.selectOption("#scenario", "jump");
        await run();
        await p.selectOption("#scenario", "sag");
        await run();
        await ctx.setOffline(true);
        await p.reload();
        await wait("Preview");
        await ctx.setOffline(false);
        assert.deepEqual(errors, []);
        assert(
            requests.every(
                ([method, url, len]) =>
                    method === "GET" &&
                    !len &&
                    url.startsWith(origin + "/") &&
                    !url.includes("?"),
            ),
        );
        fs.writeFileSync(
            path.join(out, name + "-network.json"),
            JSON.stringify(requests),
        );
        await ctx.close();
        if (port === 8911) {
            for (const [pattern, msg] of [
                ["missing", "Missing manifest"],
                ["stale", "Stale manifest"],
                ["bad", "Corrupt Wasm"],
                ["unsupported", "Workers, secure"],
                ["crash", "Worker failed"],
                ["timeout", "Worker timeout"],
            ]) {
                const q = await browser.newPage({ serviceWorkers: "block" });
                if (pattern === "missing")
                    await q.route("**/manifest.json", (r) =>
                        r.fulfill({ status: 404 }),
                    );
                if (pattern === "stale")
                    await q.route("**/manifest.json", (r) =>
                        r.fulfill({ json: { schema: "obsolete" } }),
                    );
                if (pattern === "bad")
                    await q.route("**/*.wasm", (r) =>
                        r.fulfill({
                            contentType: "application/wasm",
                            body: "garbage",
                        }),
                    );
                if (pattern === "unsupported")
                    await q.addInitScript(() => (window.Worker = undefined));
                if (pattern === "crash" || pattern === "timeout")
                    await q.route("**/worker.*.js", (r) =>
                        r.fulfill({
                            contentType: "text/javascript",
                            body:
                                pattern === "crash"
                                    ? "throw Error('test')"
                                    : "onmessage=()=>{}",
                        }),
                    );
                await q.goto(origin);
                await q
                    .locator("#state")
                    .filter({ hasText: msg })
                    .waitFor({ timeout: 9500 });
                assert(await q.locator("#save").isDisabled());
                await q.close();
            }
        }
        console.log(name, "passed", requests.length, "requests");
    } finally {
        await browser.close();
    }
}
(async () => {
    for (const port of [8911, 8912])
        for (const [engine, exe] of [
            [chromium, process.env.CHROMIUM_PATH],
            [firefox, process.env.FIREFOX_PATH],
        ])
            try {
                await check(engine, exe, port);
            } catch (e) {
                console.error(engine.name(), port, e.message.slice(0, 380));
                process.exitCode = 1;
            }
})();
