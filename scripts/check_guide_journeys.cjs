// Run with Playwright against a nested local build, e.g. /bench/ on localhost.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

async function inspect(browser, base, mode, width) {
  const context = await browser.newContext({ viewport: { width, height: 960 } });
  try {
    const page = await context.newPage();
    const errors = [];
    page.setDefaultTimeout(12000);
    page.on("pageerror", e => errors.push(e.message));
    page.on("response", r => {
      if (r.status() >= 400) errors.push([r.status(), r.url()]);
    });
    await page.goto(base);
    await page.evaluate(() => document.fonts.ready);
    const routes = page.locator(".journey-list li > a");
    const expected = [
      mode === "phase" ? "lab/" : "laboratory/",
      mode === "studio" ? "laboratory/studies.html#studio" : "researcher/",
      "panel/#generate-the-historical-controls-once",
      "coverage/",
    ];
    assert.deepEqual(await routes.evaluateAll(as => as.map(a => a.href)), expected.map(x => base+x));
    assert.equal(await page.locator(".ofb-action").getAttribute("href"), expected[0]);
    assert.equal(await page.locator('a[href*="#studio"]').count(), mode === "studio" ? 1 : 0);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    if (process.env.OFB_SCREENSHOTS) {
      await page.locator(".ofb-journeys").screenshot({path: process.env.OFB_SCREENSHOTS + "/" + mode + width + ".png"});
    }
    const skip = await page.locator(".md-skip").getAttribute("href");
    assert.equal(await page.locator(skip).count(), 1);
    const links = await page.locator(".journey-list a").evaluateAll(as => as.map(a => a.href));
    for (const link of links) {
      assert.ok(link.startsWith(base));
      await page.goto(base);
      let reached = false;
      for (let i=0; i<50; i++) {
        await page.keyboard.press("Tab");
        assert.ok(await page.evaluate(() => {
          const box = document.activeElement.getBoundingClientRect();
          return box.right > 0 && box.left < innerWidth;
        }), "Keyboard entered an off-screen element");
        if (await page.evaluate(href => document.activeElement.href === href && !!document.activeElement.closest(".journey-list"), link)) {
          reached = true;
          break;
        }
      }
      assert.ok(reached, "Keyboard cannot reach " + link);
      await Promise.all([page.waitForURL(link),page.keyboard.press("Enter")]);
      if (link.endsWith("#studio")) {
        await page.locator("#title").filter({hasText:"Method studio"}).waitFor();
        await page.locator("#language").waitFor();
      } else if (link.endsWith("/laboratory/")) {
        await page.locator("#run").waitFor();
      } else if (link.endsWith("/lab/")) {
        await page.locator("#phase-lab").waitFor();
      } else if (link.endsWith("/researcher/")) {
        assert.match(await page.locator("article").innerText(), /ofb benchmark method.py/);
      } else if (link.endsWith("/coverage/")) {
        const csv = await page.locator("#coverage-csv").getAttribute("href");
        const response = await context.request.get(new URL(csv, link).href);
        assert.equal(response.status(), 200);
        assert.equal((await response.text()).trim().split("\n").length, 1121);
      } else {
        await page.locator(new URL(link).hash).waitFor();
      }
    }
    assert.deepEqual(errors, []);
    console.log(mode, width, "OK");
  } finally {
    await context.close();
  }
}

(async () => {
  const [base, mode] = process.argv.slice(2);
  assert.ok(["phase","quick","studio"].includes(mode));
  const url = new URL(base);
  assert.ok(["localhost","127.0.0.1"].includes(url.hostname));
  assert.ok(url.pathname.length > 1 && base.endsWith("/"));
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
  try {
    for (const width of [1366, 390, 320]) await inspect(browser, base, mode, width);
  } finally {
    await browser.close();
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
