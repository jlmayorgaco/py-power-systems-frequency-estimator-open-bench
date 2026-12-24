// Run with a local Playwright installation and an already generated report.
const assert = require("node:assert/strict");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright");

async function inspect(browser, url, width) {
  const context = await browser.newContext({offline:true, viewport:{width,height:930}});
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", error => errors.push(String(error)));
  page.on("request", request => {
    if (!request.url().startsWith("file:")) errors.push(request.url());
  });
  await page.goto(url);
  assert.equal(page.url(), url);
  assert.match(await page.title(), /OpenFreqBench/);
  assert.match(await page.locator("h1").innerText(), /Frequency estimator/);
  const checkWidth = async () => {
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  };
  await checkWidth();
  const condition = page.locator("main > details").first();
  const trigger = condition.locator(":scope > summary");
  await trigger.focus();
  await page.keyboard.press("Enter");
  assert.equal(await condition.getAttribute("open"), null);
  await page.keyboard.press("Space");
  assert.notEqual(await condition.getAttribute("open"), null);
  await page.keyboard.press("Tab");
  assert.match(await page.locator(":focus").innerText(), /First/);
  await page.keyboard.press("Enter");
  assert.equal(await condition.locator("article details").first().getAttribute("open"), null);
  await page.keyboard.press("Enter");
  const figure = condition.locator("img").first();
  await figure.scrollIntoViewIfNeeded();
  await figure.evaluate(img => img.decode());
  assert.ok(await figure.isVisible());
  await checkWidth();
  await page.keyboard.press("Tab");
  assert.equal(await page.locator(":focus").getAttribute("class"), "trace");
  if (process.env.OFB_SCREENSHOTS) {
    await page.screenshot({path:path.join(process.env.OFB_SCREENSHOTS,"layout-"+width+".png")});
    if (width > 1000) {
      await figure.screenshot({path:path.join(process.env.OFB_SCREENSHOTS,"trace.png")});
    }
  }
  const table = condition.locator(".grid").first();
  await table.focus();
  await page.keyboard.press("End");
  assert.ok(await table.locator("tbody tr").count() >= 3);
  assert.deepEqual(errors, []);
  console.log("Offline keyboard and layout passed",width);
  await context.close();
}

(async () => {
  const url = pathToFileURL(path.resolve(process.argv[2],"index.html")).href;
  const browser = await chromium.launch({headless:true});
  try {
    for (const width of [360,1280]) await inspect(browser,url,width);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
