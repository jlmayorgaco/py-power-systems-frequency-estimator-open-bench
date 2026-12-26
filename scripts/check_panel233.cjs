/* Test-only instrumentation of a local build. Capture full rows before rendering. */
const { chromium } = require(process.env.PLAYWRIGHT_PATH || "playwright");
const fs = require("node:fs");
const assert = require("node:assert/strict");
const [url, save] = process.argv.slice(2);
const probe = `
self.onmessage=async ({data})=>{
 try {
  await setup("panel",accelerator.sha256);
  python.runPython(\`import json, runtime, hot233, numpy as np, time
outputs = []
real_score = runtime.score
def capture(y, r):
    outputs.append(y.copy())
    return real_score(y,r)
runtime.score = capture
def trial(name,reverse):
    outputs.clear()
    stats={}
    for use in ([True,False] if reverse else [False,True]):
        start=time.perf_counter()
        report=json.loads(runtime.run(name,0,include_plot=False,accelerated=filters if use else None))
        stats["accelerated" if use else "reference"]=time.perf_counter()-start
        assert not report["failures"],report["failures"]
    a,b=outputs
    assert a.shape==b.shape==(16,8001)
    assert np.array_equal(np.isfinite(a),np.isfinite(b))
    assert np.allclose(a,b,atol=1e-8,rtol=1e-10,equal_nan=True)
    stats["max_hz"]=np.nanmax(np.abs(a-b),axis=1).tolist()
    stats["prefix_entries"]=[len(d) for d in hot233._PREFIX_CACHE.values()]
    stats["case"]=name
    return json.dumps(stats)
\`);
  for (const [i,id] of data.entries()){
   const row=python.runPython("trial('"+id+"', "+(i%2===0?"True":"False")+")");
   self.postMessage(JSON.parse(row));
  }
 }catch(e){self.postMessage({error:String(e)})}
};
`;
async function main() {
    assert(["127.0.0.1", "localhost"].includes(new URL(url).hostname));
    const b = await chromium.launch({
        executablePath: process.env.CHROMIUM_PATH,
    });
    try {
        const ctx = await b.newContext({ serviceWorkers: "block" });
        await ctx.route(/\/research-worker\.[0-9a-f]+\.js$/, async (route) => {
            const response = await route.fetch();
            await route.fulfill({
                response,
                body: (await response.text()) + "\n" + probe,
            });
        });
        const p = await ctx.newPage();
        p.on("console", (m) => console.log(m.text().slice(0, 400)));
        await p.goto(url + "studies.html");
        const rows = await p.evaluate(
            async () =>
                new Promise((resolve, reject) => {
                    const w = new Worker(build.worker);
                    const cases = ["F01", "F02", "F34"];
                    const out = [];
                    w.onerror = (e) => reject(Error(e.message));
                    w.onmessage = ({ data }) => {
                        if (data.error || data.progress)
                            return reject(
                                Error(
                                    data.error ||
                                        "Missing test instrumentation",
                                ),
                            );
                        console.log(JSON.stringify(data));
                        out.push(data);
                        if (out.length === cases.length) {
                            w.terminate();
                            resolve(out);
                        }
                    };
                    w.postMessage(cases);
                }),
        );
        assert.deepEqual(rows[0].prefix_entries, [1, 1, 1]);
        assert.deepEqual(rows[1].prefix_entries, [1, 1, 1]);
        fs.writeFileSync(
            save,
            JSON.stringify({ browser: b.version(), rows }, null, 2),
            { flag: "wx" },
        );
    } finally {
        await b.close();
    }
}
main().catch((e) => {
    console.error(e);
    process.exitCode = 1;
});
