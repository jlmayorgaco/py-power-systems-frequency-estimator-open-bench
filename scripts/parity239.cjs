"use strict";
const fs = require("node:fs");

// This function is serialized into each browser. It has no host closures.
async function runModule({module64, input64, origin, method, expectedDigest, actualDigest}) {
  if (expectedDigest !== actualDigest) throw Error("Stale module digest");
  const decode = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
  const bytes = decode(module64), input = decode(input64);
  if (input.byteLength % 8 || input.byteLength / 8 > 65536) throw Error("Invalid dimensions");
  const v = new Float64Array(input.buffer), n = v.length;
  const begin = performance.now();
  const mod = await WebAssembly.compile(bytes);
  if (WebAssembly.Module.imports(mod).length) throw Error("Imports forbidden");
  const w = (await WebAssembly.instantiate(mod)).exports;
  w._initialize();
  if (w.ofb_stream_version() !== 2 || w.memory.buffer.byteLength !== 4194304)
    throw Error("Incompatible ABI");
  const cold = performance.now() - begin;
  const base = w.ofb_wire(), src = base + 256;
  const y = src + 8*n, t = y + 8*n, valid = t + 8*n, codes = valid + n;
  const mem = w.memory.buffer;
  if (codes+n > mem.byteLength) throw Error("Wire overflow");
  const copyStart = performance.now();
  new Float64Array(mem,src,n).set(v);
  const copy = performance.now() - copyStart;
  function init() {
    if (w.ofb_stream_init(base,256,method,origin)) throw Error("Init failed");
  }
  function push(offset, size) {
    const status = w.ofb_stream_push(base,256,src+8*offset,size,y+8*offset,t+8*offset,
                                    valid+offset,codes+offset);
    if (status) throw Error("Push failed: " + status);
  }
  function snapshot() {
    return [new Float64Array(mem,t,n).slice(),new Float64Array(mem,y,n).slice(),
            new Uint8Array(mem,valid,n).slice(),new Uint8Array(mem,codes,n).slice()];
  }
  init(); push(0,n);
  const result = snapshot();
  init();
  const split = Math.min(37,n);
  push(0,split); push(split,n-split);
  const chunked = snapshot();
  for (let k=0;k<4;k++) for(let i=0;i<n;i++)
    if (!Object.is(result[k][i],chunked[k][i])) throw Error("Reset/chunk mismatch");
  init();
  if (w.ofb_stream_push(base,256,src,65537,y,t,valid,codes) !== 1) throw Error("Dimension guard");
  const old = new Float64Array(mem,src,n)[0];
  new Float64Array(mem,src,n)[0] = NaN;
  if (w.ofb_stream_push(base,256,src,n,y,t,valid,codes) !== 3) throw Error("Input guard");
  new Float64Array(mem,src,n)[0] = old;
  push(0,n);
  for (let k=0;k<4;k++) {
    const now = snapshot()[k];
    for(let i=0;i<n;i++) if (!Object.is(result[k][i],now[i])) throw Error("Failed push changed state");
  }
  const start = performance.now();
  for(let j=0;j<10;j++) { init(); push(0,n); }
  const warm = performance.now() - start;
  function encode(a) {
    const b = new Uint8Array(a.buffer,a.byteOffset,a.byteLength);
    let s = ""; for(let i=0;i<b.length;i++) s += String.fromCharCode(b[i]);
    return btoa(s);
  }
  return {arrays:result.map(encode), cold_ms:cold, copy_ms:copy, warm_ms:warm,
          warm_samples:n*10, linear_memory_bytes:mem.byteLength};
}

async function main() {
  const job = JSON.parse(fs.readFileSync(process.argv[2],"utf8"));
  const runtime = process.argv[3];
  if (!Array.isArray(job) || !job.length) throw Error("Nonempty parity jobs required");
  if (!["node", "chromium", "firefox"].includes(runtime)) throw Error("Unsupported runtime");
  let browser, page;
  if (runtime !== "node") {
    const playwright = require(process.env.PLAYWRIGHT_PATH || "playwright");
    browser = await playwright[runtime].launch({headless:true, executablePath:process.env["PARITY_"+runtime.toUpperCase()+"_EXECUTABLE"] || undefined});
    page = await browser.newPage();
  }
  try {
    // A stale digest and malformed module must fail before execution.
    if (job.length) {
      const test = {...job[0], actualDigest:"stale"};
      try { await runModule(test); throw Error("Stale accepted"); }
      catch (e) { if (e.message !== "Stale module digest") throw e; }
      try { await runModule({...job[0], module64:"AAAA"}); throw Error("Corruption accepted"); }
      catch (e) { if (e.message === "Corruption accepted") throw e; }
    }
    const results = [];
    for (const item of job) {
      const r = page ? await page.evaluate(runModule,item) : await runModule(item);
      r.runtime_version = browser ? browser.version() : process.version;
      if (!browser) r.process_rss_bytes = process.memoryUsage().rss;
      results.push(r);
    }
    process.stdout.write(JSON.stringify(results));
  } finally { if (browser) await browser.close(); }
}
if (require.main === module) main().catch(e=>{console.error(e); process.exitCode=1;});
module.exports = {runModule};
