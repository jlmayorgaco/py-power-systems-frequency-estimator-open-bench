// Check nested local builds using Playwright and axe-core. Manual review is separate.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");

async function exercise(browser, base, width, scale) {
    const ctx = await browser.newContext({
        viewport: { width, height: 850 },
        deviceScaleFactor: scale,
    });
    const p = await ctx.newPage();
    p.setDefaultTimeout(30000);
    const errors = [];
    const warnings = [];
    p.on("pageerror", (e) => errors.push(e.message));
    const inspect = async (label) => {
        await p.evaluate(() => document.fonts.ready);
        const result = await p.evaluate(async () => {
            const ax = await axe.run(document, {
                runOnly: {
                    type: "tag",
                    values: [
                        "wcag2a",
                        "wcag2aa",
                        "wcag21a",
                        "wcag21aa",
                        "wcag22aa",
                    ],
                },
            });
            return ax.violations.map((v) => ({
                id: v.id,
                targets: v.nodes.slice(0, 4).map((n) => n.target),
            }));
        });
        if (result.length) warnings.push([label, result]);
        console.log(label, width, scale, JSON.stringify(result));
        assert.ok(
            await p.evaluate(
                () => document.documentElement.scrollWidth <= innerWidth,
            ),
            label + " page overflow",
        );
    };
    const checkRegion = async (region) => {
        assert.equal(await region.getAttribute("tabindex"), "0");
        assert.equal(await region.getAttribute("role"), "region");
        await region.focus();
        assert.ok(await region.evaluate((el) => el === document.activeElement));
        if (await region.evaluate((el) => el.scrollWidth > el.clientWidth)) {
            await p.keyboard.press("ArrowRight");
            await p.waitForFunction(
                () => document.activeElement.scrollLeft > 0,
            );
        }
    };
    try {
        await p.addInitScript({ path: require.resolve("axe-core/axe.min.js") });
        await p.goto(base);
        await p.locator("#state").filter({ hasText: "Preview" }).waitFor();
        await inspect("Quick");
        assert.ok((await p.locator('#metrics th[scope="row"]').count()) >= 2);
        await checkRegion(
            p.locator(".scroll").filter({ has: p.locator("#metrics") }),
        );
        const quick = p.locator("#plot-data-rows tr");
        await p.locator("#plot-data summary").focus();
        await p.keyboard.press("Enter");
        await quick.last().waitFor();
        const checkTimes = async (rows, count, start, last) => {
            assert.equal(await rows.count(), count);
            for (const [i, time] of [
                [0, start],
                [count - 1, last],
            ]) {
                assert.equal(
                    Number(
                        await rows
                            .nth(i)
                            .locator('th[scope="row"]')
                            .innerText(),
                    ),
                    time,
                );
            }
        };
        await checkTimes(quick, 3001, -50, 250);
        await checkRegion(p.locator("#plot-data .scroll"));
        await p.locator("#zoom").focus();
        await p.keyboard.press("Space");
        await checkTimes(quick, 801, -20, 60);
        await inspect("Zoom");
        await p.goto(base + "studies.html#studio");
        await p.locator("#state").filter({ hasText: "Ready" }).waitFor();
        await inspect("Studio");
        const target = await p.locator("#accelerate").boundingBox();
        assert.ok(
            target.width >= 24 && target.height >= 24,
            "accelerator target",
        );
        await p.locator("#accelerate").focus();
        await p.keyboard.press("Space");
        assert.ok(await p.isChecked("#accelerate"));
        const editor = p.locator(".CodeMirror");
        const field = p.getByRole("textbox", {
            name: "Estimator source code",
            exact: true,
        });
        const focused = async (locator) =>
            assert.ok(
                await locator.evaluate((el) => el === document.activeElement),
            );
        await p.locator("#prepare").focus();
        await p.keyboard.press("Tab");
        await focused(field);
        await p.keyboard.press("Tab");
        await focused(p.locator("#detach"));
        await p.keyboard.press("Shift+Tab");
        await focused(field);
        await p.keyboard.press("Control+End");
        const scroll = () =>
            editor.evaluate((el) => el.CodeMirror.getScrollInfo());
        const bottom = await scroll();
        if (bottom.height > bottom.clientHeight + 4) assert.ok(bottom.top > 0);
        await p.keyboard.press("Control+Home");
        assert.ok((await scroll()).top < 5);
        // Capture the exact text immediately, before the editor's deferred poll.
        const download = p.waitForEvent("download");
        await p.keyboard.insertText("# local note\n");
        await p.evaluate(() => document.getElementById("save-code").click());
        const stream = await (await download).createReadStream();
        let saved = "";
        for await (const chunk of stream) saved += chunk;
        assert.match(saved, /^# local note/);
        await p
            .locator("#diagnostic")
            .filter({ hasText: "Source download requested" })
            .waitFor();
        const catalog = p.locator('a[href="studies.html#registry"]').first();
        await catalog.focus();
        await p.keyboard.press("Enter");
        await p.locator("dialog[open]").waitFor();
        await p.keyboard.press("Escape");
        await p.locator("dialog[open]").waitFor({ state: "hidden" });
        await focused(catalog);
        assert.ok(
            await editor.evaluate((el) =>
                el.CodeMirror.getValue().includes("# local note"),
            ),
        );
        await p.locator("#prepare").focus();
        await p.keyboard.press("Enter");
        await p
            .locator("#diagnostic")
            .filter({ hasText: "Prepared" })
            .waitFor();
        await focused(p.locator("#prepare"));
        await p.locator("#start").focus();
        await p.keyboard.press("Enter");
        await p
            .locator("#state")
            .filter({ hasText: "Finished" })
            .waitFor({ timeout: 150000 });
        await focused(p.locator("#download"));
        await checkRegion(p.locator("#view .scroll"));
        await p.locator("#trace-data summary").focus();
        await p.keyboard.press("Enter");
        const trace = p.locator("#trace-data-rows tr");
        await trace.last().waitFor();
        await checkTimes(trace, 401, -300, 500);
        const label = async (n) =>
            Number(await trace.nth(n).locator("th").first().innerText());
        assert.equal(await label(150), 0);
        await checkRegion(p.locator("#trace-data .scroll"));
        await inspect("F34");
        p.once("dialog", async (dialog) => dialog.accept());
        await p.locator("#forget").focus();
        await p.keyboard.press("Enter");
        await p.locator("#state").filter({ hasText: "Ready" }).waitFor();
        await focused(p.locator("#start"));
        assert.deepEqual(errors, []);
        assert.deepEqual(warnings, []);
    } finally {
        await ctx.close();
    }
}

(async () => {
    const base = process.argv[2];
    assert.ok(base.endsWith("/") && new URL(base).hostname === "127.0.0.1");
    const browser = await chromium.launch({
        executablePath: process.env.CHROMIUM_PATH,
    });
    try {
        // A 640-pixel display at 200% has 320 CSS pixels for layout.
        for (const [width, scale] of [
            [320, 1],
            [320, 2],
            [1280, 1],
        ])
            await exercise(browser, base, width, scale);
    } finally {
        await browser.close();
    }
})().catch((e) => {
    console.error(e);
    process.exitCode = 1;
});
