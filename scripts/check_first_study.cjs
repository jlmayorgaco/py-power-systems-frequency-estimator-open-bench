// An automated cold visit is a smoke test, never a usability participant.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");

// Request spans overlap and may include a service worker. Count their union.
function requestSpan(intervals, start, end) {
    const parts = intervals
        .map(([a, b]) => [Math.max(a, start), Math.min(b, end)])
        .filter(([a, b]) => b > a)
        .sort(([a], [b]) => a - b);
    if (!parts.length) return null;
    let covered = 0, cursor = start;
    for (const [a, b] of parts) {
        covered += Math.max(0, b - Math.max(cursor, a));
        cursor = Math.max(cursor, b);
    }
    return Math.round(covered);
}

async function check(browser, url, folder) {
    const context = await browser.newContext({acceptDownloads:true});
    const spans = [], errors = [];
    context.on("requestfinished", r => {
        const t = r.timing();
        if (t.startTime > 0 && t.responseEnd >= 0)
            spans.push([t.startTime, t.startTime + t.responseEnd]);
    });
    const p = await context.newPage();
    p.on("pageerror", e => errors.push(e.message));
    await p.goto(url, {waitUntil:"domcontentloaded"});
    await p.waitForFunction(() =>
        document.querySelector("#case").value === "F34" &&
        document.querySelector("#plan").textContent.includes("1 condition × 1 block × 16 methods · 16 evaluations") &&
        document.querySelector("#state").textContent === "Ready" &&
        !document.querySelector("#start").disabled);
    for (const selector of ["#repeat", "#slots"]) assert.equal(await p.inputValue(selector), "1");
    assert.equal(await p.isChecked("#accelerate"), false);
    await p.evaluate(() => {
        const state = document.querySelector("#state");
        const t = window.visit = {origin:performance.timeOrigin, ready:performance.now()};
        document.querySelector("#start").addEventListener("click", () => {
            t.click = performance.now();
        }, {once:true, capture:true});
        new MutationObserver(() => {
            if (/^F34 · ekf · 0 \/ 1$/.test(state.textContent)) t.first ??= performance.now();
            if (state.textContent === "Finished · 1 / 1") t.finish ??= performance.now();
        }).observe(state, {subtree:true,childList:true,characterData:true});
    });
    await p.click("#start");
    await p.waitForFunction(() => window.visit.finish, null, {timeout:240000});
    assert.equal(await p.locator("#rows tr").count(),16);
    assert.ok(await p.isEnabled("#download"));
    const post = (await p.locator("#cols th").allTextContents()).findIndex(x => x.includes("Post"));
    assert.ok(post > 0);
    const shown = {};
    for (const method of ["ekf", "zcd"]) {
        await p.selectOption("#trace",method);
        // Older panels used a data cell for the method. Newer tables expose
        // a row header. Keep the score index relative to the full row.
        const row = p.locator("#rows tr").filter({
            has: p.locator(":is(th, td):first-child", {hasText: new RegExp("^"+method+"$")}),
        });
        assert.equal(await row.count(), 1);
        const value = await row.locator(":scope > :is(th, td)").nth(post).innerText();
        assert.ok(value.trim().length > 0);
        shown[method] = Number(value);
        assert.ok(Number.isFinite(shown[method]));
    }
    const pending = p.waitForEvent("download");
    await p.click("#download");
    const download = await pending;
    assert.equal(download.suggestedFilename(),"panel-web-v1.json");
    const file = path.join(folder,download.suggestedFilename());
    await download.saveAs(file);
    const t = await p.evaluate(() => ({...window.visit, saved:performance.now()}));
    const receipt = JSON.parse(fs.readFileSync(file,"utf8"));
    assert.equal(receipt.protocol,"panel-web-v1");
    assert.deepEqual(receipt.conditions,["F34"]);
    assert.equal(receipt.blocks,1);
    assert.equal(receipt.complete,true);
    assert.equal(receipt.methods.length,16);
    assert.equal(receipt.records.length,1);
    const record = receipt.records[0];
    assert.equal(record.block,0);
    assert.equal(record.case,"F34");
    assert.deepEqual(record.failures,[]);
    assert.equal(record.scores.post.length,16);
    for (const [method,value] of Object.entries(shown)) {
        const score = record.scores.post[receipt.methods.indexOf(method)];
        assert.ok(Number.isFinite(score) && Math.abs(value-score) <= 0.000051);
    }
    assert.deepEqual(errors,[]);
    const result = {
        automated:true, browser:"Chromium "+browser.version(), protocol:receipt.protocol,
        engine:receipt.engine, input_sha256:record.input_sha256, displayed_post_mhz:shown,
        navigation_to_ready_ms:Math.round(t.ready),
        request_union_ms:requestSpan(spans,t.origin,t.origin+t.finish),
        run_to_first_method_ms:t.first ? Math.round(t.first-t.click) : null,
        first_method_to_finished_ms:t.first ? Math.round(t.finish-t.first) : null,
        navigation_to_saved_ms:Math.round(t.saved),
    };
    fs.writeFileSync(path.join(folder,"automation.json"),JSON.stringify(result,null,2)+"\n");
    console.log(result);
}

(async () => {
    const [url,folder] = process.argv.slice(2);
    const site = new URL(url);
    assert.ok(["localhost","127.0.0.1"].includes(site.hostname));
    assert.ok(site.pathname.endsWith("/studies.html") && !site.hash && !site.search);
    fs.mkdirSync(folder,{recursive:true});
    const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
    try { await check(browser,url,folder); } finally { await browser.close(); }
})().catch(e => {console.error(e); process.exitCode=1;});
