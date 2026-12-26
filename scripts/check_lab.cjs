// Run against two loopback servers. Only synthetic inputs and local assets are used.
const { chromium, firefox } = require(
    process.env.PLAYWRIGHT_PATH || "playwright",
);
const assert = require("node:assert/strict");
const fs = require("node:fs"),
    path = require("node:path");
const [out, wasm] = process.argv.slice(2);
fs.mkdirSync(out, { recursive: true });
function leb(n) {
    const b = [];
    while (n >= 128) {
        b.push((n & 127) | 128);
        n >>>= 7;
    }
    b.push(n);
    return b;
}
function section(id, data) {
    return [id, ...leb(data.length), ...data];
}
function candidateModule(loop = false) {
    const types = [
        3, 0x60, 0, 1, 0x7f, 0x60, 0, 0, 0x60, 2, 0x7c, 0x7c, 1, 0x7c,
    ];
    const names = ["version", "reset", "step"];
    const exports = [3];
    names.forEach((name, i) => {
        const bytes = Buffer.from(name);
        exports.push(...leb(bytes.length), ...bytes, 0, i);
    });
    const bodies = [
        [0, 0x41, 1, 0x0b],
        [0, 0x0b],
    ];
    let step = loop
        ? [0, 0x03, 0x40, 0x0c, 0, 0x0b, 0x44, ...new Array(8).fill(0), 0x0b]
        : [0, 0x44, ...new Array(8).fill(0), 0x0b];
    bodies.push(step);
    const code = [3, ...bodies.flatMap((b) => [...leb(b.length), ...b])];
    return Buffer.from([
        0,
        97,
        115,
        109,
        1,
        0,
        0,
        0,
        ...section(1, types),
        ...section(3, [3, 0, 1, 2]),
        ...section(7, exports),
        ...section(10, code),
    ]);
}
const importedModule = Buffer.from([
    0,
    97,
    115,
    109,
    1,
    0,
    0,
    0,
    ...section(2, [1, 0, 0, 0, 0]),
]);
function tutorialExpected(id = 0, scenario = "ramp") {
    const v = new Float64Array(8001);
    let state = 241000 + id;
    const random = () =>
        (state = (Math.imul(state, 1664525) + 1013904223) >>> 0) / 4294967296;
    const phase = random() * Math.PI * 2;
    for (let i = 0; i < v.length; i++) {
        const t = (i - 3000) / 10000,
            p = Math.max(0, t),
            ramp = scenario === "ramp" ? -2 : 0;
        v[i] =
            (i >= 3000 && scenario === "sag" ? 0.75 : 1) *
                Math.cos(
                    phase +
                        Math.PI * 2 * (60 * t + 0.5 * ramp * p * p) +
                        (i >= 3000 && scenario === "jump" ? Math.PI / 4 : 0),
                ) +
            0.002 * (random() - 0.5);
    }
    let previous = 0,
        previousTime = 0,
        anchor = 0,
        held = 0;
    let havePrevious = false,
        haveAnchor = false,
        haveHeld = false,
        haveTime = false,
        lastTime = 0;
    const all = [];
    for (let i = 0; i < v.length; i++) {
        const time = i / 10000 - 0.3,
            voltage = v[i];
        if (!Number.isFinite(voltage) || (haveTime && time <= lastTime)) {
            havePrevious = haveAnchor = haveHeld = haveTime = false;
            previous = previousTime = anchor = held = lastTime = 0;
            all.push(NaN);
            continue;
        }
        lastTime = time;
        haveTime = true;
        if (havePrevious && previous <= 0 && voltage > 0) {
            const fraction = -previous / (voltage - previous);
            const crossing = time - (1 - fraction) * (time - previousTime);
            if (haveAnchor && crossing > anchor) {
                held = 1 / (crossing - anchor);
                haveHeld = true;
            }
            anchor = crossing;
            haveAnchor = true;
        }
        previous = voltage;
        previousTime = time;
        havePrevious = true;
        all.push(haveHeld ? held : NaN);
    }
    return all.slice(3001);
}
function assertTutorialOutput(actual, expected) {
    assert.equal(actual.length, expected.length);
    assert.equal(
        actual.filter(Number.isFinite).length,
        5000,
        "tutorial finite-output mask",
    );
    for (const [i, hz] of [
        [0, 60.00768222912909],
        [999, 59.840090794426146],
        [1999, 59.641719125334426],
        [2999, 59.438494939465876],
        [4999, 59.03853225798215],
    ])
        assert.ok(
            Math.abs(actual[i] - hz) <= 1e-9,
            `known tutorial.cpp value at ${i}`,
        );
    for (let i = 0; i < actual.length; i++) {
        assert.equal(
            actual[i] === null,
            !Number.isFinite(expected[i]),
            `tutorial mask at ${i}`,
        );
        if (actual[i] !== null)
            assert.ok(
                Math.abs(actual[i] - expected[i]) <= 1e-9,
                `tutorial value at ${i}`,
            );
    }
}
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
        const noOverflow = async () =>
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
        const tutorial = (await save("-candidate")).trials[0].samples[2];
        assertTutorialOutput(tutorial, tutorialExpected(0, "ramp"));
        await noOverflow();
        await p.selectOption("#scenario", "jump");
        await run();
        await p.selectOption("#scenario", "ramp");
        await run();
        const tutorialReset = (await save("-candidate-reset")).trials[0]
            .samples[2];
        assert.deepEqual(
            tutorialReset,
            tutorial,
            "candidate reset must reproduce tutorial output and mask",
        );
        await noOverflow();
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
        await noOverflow();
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
            for (const [label, bytes, message, timeout] of [
                [
                    "real-import",
                    importedModule,
                    "Unsupported candidate Wasm",
                    9500,
                ],
                [
                    "real-infinite",
                    candidateModule(true),
                    "Worker timeout",
                    10500,
                ],
            ]) {
                const qctx = await browser.newContext({
                    viewport: { width: 375, height: 812 },
                    serviceWorkers: "block",
                });
                const qrequests = [];
                qctx.on("request", (r) =>
                    qrequests.push([
                        r.method(),
                        r.url(),
                        r.postData()?.length || 0,
                    ]),
                );
                const q = await qctx.newPage();
                await q.goto(origin);
                await q
                    .locator("#state")
                    .filter({ hasText: "Preview" })
                    .waitFor();
                await q.selectOption("#blocks", "1");
                await q.locator("summary").first().click();
                await q.selectOption("#kind", "wasm");
                await q.setInputFiles("#file", {
                    name: `${label}.wasm`,
                    mimeType: "application/wasm",
                    buffer: bytes,
                });
                await q.click("#run");
                await q
                    .locator("#state")
                    .filter({ hasText: message })
                    .waitFor({ timeout });
                assert(
                    await q.locator("#save").isDisabled(),
                    `${label} must not produce results`,
                );
                assert.equal(
                    await q.evaluate(
                        () =>
                            document.documentElement.scrollWidth <= innerWidth,
                    ),
                    true,
                );
                assert(
                    qrequests.every(
                        ([method, url, len]) =>
                            method === "GET" &&
                            !len &&
                            url.startsWith(origin + "/") &&
                            !url.includes("?"),
                    ),
                );
                await qctx.close();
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
