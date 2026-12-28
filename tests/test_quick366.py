"""The Quick control comparison must survive changes to a candidate's mask."""

import json
from pathlib import Path
import shutil
import subprocess

import pytest
from scripts.verify_lab import ENGINE, verify

ROOT = Path(__file__).resolve().parents[1]


def test_quick_phase_and_delay_disclosures():
    phases = [
        ((1664525 * (241000 + i) + 1013904223) % 2**32) * 360 / 2**32
        for i in range(120)
    ]
    html = (ROOT / "web/lab/index.html").read_text(encoding="utf8")
    assert f"{min(phases):.1f}° to {max(phases):.1f}°" in html
    assert "\u22120.3 s to +0.5 s" in html
    assert "0\u201380 ms" in html


def test_quick_control_mask_and_legacy_export(tmp_path):
    node = shutil.which("node")
    local = ROOT / "web/panel/node_modules/typescript/bin/tsc"
    compiler = [node, str(local)] if local.is_file() else [shutil.which("tsc")]
    if not node or not compiler[0]:
        pytest.skip("Quick UI test needs Node and TypeScript")
    subprocess.run(
        [
            *compiler,
            "web/lab/app.ts",
            "--strict",
            "--target",
            "es2022",
            "--outDir",
            tmp_path,
        ],
        cwd=ROOT,
        check=True,
    )
    # Use the actual compiled controller with an in-memory table and download.
    harness = """
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const node = (tag = "div") => ({
    tagName: tag.toUpperCase(),
    addEventListener(type, listener) { this["on" + type] = listener; },
    get cells() { return this.children; },
    children: [], append(child) { this.children.push(child); },
    replaceChildren() { this.children = []; }, click() {},
});
const elements = {};
let submission, download;
const ctx = vm.createContext({
    document: {
        createElement: node, querySelector: () => null,
        getElementById: id => elements[id] ??= node(),
    },
    window: { addEventListener() {}, dispatchEvent(e) { submission = e.detail; } },
    CustomEvent: class { constructor(_, opts) { this.detail = opts.detail; } },
    Blob, URL: { createObjectURL(blob) { download = blob; } }, setTimeout() {},
});
const app = fs.readFileSync("app.js", "utf8").replace("ENGINE_SHA", process.argv[2]);
vm.runInContext(app, ctx);
vm.runInContext(`
    config = { engine, total: 1, scenario: "jump", methods: ["ZeroCrossing", "EKF_Freq",
        "Wasm-v1"], spec: null, candidate: "a".repeat(64) };
    const ref = new Float64Array(8001).fill(60);
    const zc = ref.slice().fill(61, 3001, 3251);
    const ekf = ref.slice().fill(62);
    const candidate = ref.slice().fill(NaN, 3001, 3251);
    records.set(0, { id: 0, ref, series: [zc, ekf, candidate], updates: [1, 5000] });
    results();
    button("save").onclick();
`, ctx);
assert.equal(typeof elements["plot-data"].ontoggle, "function");
assert.equal(elements.metrics.children[0].cells[0].scope, "row");
assert.equal(elements.metrics.children[0].cells[0].textContent, "ZeroCrossing");
assert.equal(elements.metrics.children[0].cells[1].tagName, "TD");
const cell = (i, j) => elements.metrics.children[i].children[j].textContent;
assert.equal(cell(0, 3), "0.000000");
assert.equal(cell(0, 5), Math.sqrt(250 / 5000).toFixed(6));
assert.equal(cell(1, 5), "2.000000");
assert.equal(cell(2, 5), "—");
assert.match(elements["mask-impact"].textContent, /250 additional samples/);
assert.deepEqual(Array.from(submission.scores), [0, 2, 0]);
vm.runInContext("candidate[3251] = NaN; results()", ctx);
assert.equal(cell(0, 3), "Withheld");
assert.equal(cell(0, 5), Math.sqrt(250 / 5000).toFixed(6));
assert.equal(submission.valid, 0);
vm.runInContext("candidate.set(ref); candidate.fill(NaN, 0, 800); results()", ctx);
assert.equal(cell(0, 3), cell(0, 5));
assert.equal(cell(1, 3), cell(1, 5));
assert.match(elements["mask-impact"].textContent, /no additional samples/);
// All controls must use a single pairwise grid, even without a candidate.
vm.runInContext(`
    config.methods.pop();
    config.candidate = null;
    records.get(0).series.pop();
    ekf.fill(NaN, 3001, 3251);
    results();
`, ctx);
assert.equal(cell(0, 5), "0.000000");
assert.equal(cell(1, 5), "2.000000");
assert.equal(elements["mask-impact"].textContent, "");
vm.runInContext("zc[3251] = NaN; results()", ctx);
assert.equal(cell(0, 5), "Withheld");
assert.equal(cell(1, 5), "Withheld");
download.text().then(text => process.stdout.write(text));
"""
    result = subprocess.run(
        [node, "-", ENGINE],
        input=harness,
        cwd=tmp_path,
        encoding="utf8",
        capture_output=True,
        check=True,
    )
    assert verify(json.loads(result.stdout))["rmse_hz"] == [0.0, 2.0, 0.0]
