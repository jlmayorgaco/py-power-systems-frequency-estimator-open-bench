// Offline parity harness. Input and output are JSON over standard streams.
"use strict";
const fs = require("node:fs");
const assert = require("node:assert/strict");
const lab = require("../docs/guide/assets/lab.js");

async function main() {
  const input = JSON.parse(fs.readFileSync(0, "utf8"));
  const kernel = await lab.instantiateKernel();
  const evaluate = angles => {
    try { return [lab.estimate(kernel, angles, 0), lab.estimate(kernel, angles, 1)]; }
    catch (error) {
      if (!(error instanceof RangeError)) throw error;
      return null;
    }
  };
  assert.ok(Number.isNaN(kernel.estimate(0, NaN, 0, 0, 0, 0, 0)));
  assert.ok(Number.isNaN(kernel.estimate(2, 0, 0, 0, 0, 0, 0)));
  for (const args of [[44, 0, false], [56, 0, false], [50, 3, false], [NaN, 0, false]]) {
    assert.throws(() => lab.syntheticAngles(...args), RangeError);
  }
  const original = globalThis.WebAssembly;
  try {
    globalThis.WebAssembly = undefined;
    await assert.rejects(lab.instantiateKernel());
    globalThis.WebAssembly = { instantiate: async () => { throw new Error("init failed"); } };
    await assert.rejects(lab.instantiateKernel());
  } finally { globalThis.WebAssembly = original; }
  const vectors = input.vectors.map(angles => ({ angles, estimates: evaluate(angles) }));
  const signals = input.parameters.map(([f, r, perturb]) => {
    const angles = lab.syntheticAngles(f, r, perturb);
    return { angles, estimates: evaluate(angles) };
  });
  process.stdout.write(JSON.stringify({ vectors, signals }));
}
main().catch(error => { process.stderr.write(String(error)); process.exitCode = 1; });
