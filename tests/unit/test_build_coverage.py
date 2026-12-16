"""Check the coverage export and case selector without running the full benchmark."""

from __future__ import annotations

import csv
from io import StringIO
from itertools import product
from pathlib import Path
import shutil
import subprocess

import pytest
from scripts.build_coverage import COLUMNS, CSV, PAGE, ROOT, build_coverage

from openfreqbench.application.matrix import plan_matrix
from openfreqbench.io.matrix import export_matrix


def test_coverage_requires_verified_full_trial(tmp_path: Path) -> None:
    plan = plan_matrix([], [], 17, 1)
    failures = [
        {
            "scenario": case,
            "method": method,
            "seed": plan["seed"],
            "status": "case_error",
            "reason": "ValueError",
            "rmse_hz": None,
            "common_rmse_hz": None,
        }
        for case, method in product(plan["scenarios"], plan["methods"])
    ]
    folder = tmp_path / "matrix"
    export_matrix(folder, plan, failures)
    summary, data = build_coverage(folder)
    assert "seed 17" in summary
    assert (folder / "manifest.sha256").read_text(encoding="ascii") in summary
    rows = list(csv.DictReader(StringIO(data)))
    assert len(rows) == plan["cells"]
    assert all(row["status"] == "case_error" and not row["rmse_hz"] for row in rows)
    (folder / "rows.csv").write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="checksum"):
        build_coverage(folder)

    partial = tmp_path / "partial"
    plan = plan_matrix(plan["methods"][:1], plan["scenarios"][:1], 17, 1)
    export_matrix(partial, plan, failures[:1])
    with pytest.raises(ValueError, match="full registry"):
        build_coverage(partial)


def test_download_covers_the_registry_and_matches_static_summary() -> None:
    plan = plan_matrix([], [], 40124, 1)
    with CSV.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        assert reader.fieldnames == list(COLUMNS)
        rows = list(reader)
    assert {row["seed"] for row in rows} == {str(plan["seed"])}
    assert [(r["scenario"], r["method"]) for r in rows] == list(
        product(plan["scenarios"], plan["methods"]),
    )
    page = PAGE.read_text(encoding="utf-8")
    assert f"Download all {len(rows):,} results (CSV)" in page
    scored = [row for row in rows if row["status"] == "scored"]
    observed = [row for row in rows if row["status"] == "observed"]
    assert f"{len(observed):,} observed and {len(scored):,} scored" in page
    assert all(r["rmse_hz"] and r["common_rmse_hz"] for r in scored)
    assert all(not r["rmse_hz"] and not r["common_rmse_hz"] for r in observed)
    shared = [int(r["common_samples"]) for r in scored]
    assert f"{min(shared)} to {max(shared)} sample times" in page


@pytest.mark.skipif(
    shutil.which("node") is None,
    reason="Node is optional for selector tests",
)
def test_case_selector() -> None:
    script = r"""
const assert = require("node:assert/strict");
const csv = require("node:fs").readFileSync("docs/guide/assets/coverage.csv", "utf8");
class Element {
  children = [];
  dataset = {};
  hidden = true;
  append(child) { this.children.push(child); }
  prepend(child) { this.children.unshift(child); }
  replaceChildren(...rows) { this.children = rows; }
  add(option) { this.append(option); }
  addEventListener(event, fn) { this[event] = fn; }
  setAttribute() {}
}
const elements = {};
const get = id => elements[id] ??= new Element();
global.document = { getElementById: get, createElement: () => new Element() };
global.Option = class { constructor(text, value) { this.value = value; } };
global.fetch = async () => ({ ok: true, text: async () => csv });
get("coverage-csv").dataset = { cases: "28", methods: "40" };
require("./docs/guide/assets/coverage.js");
setImmediate(() => {
  const select = get("coverage-case"), body = get("coverage-rows");
  assert.equal(get("coverage-controls").hidden, false);
  assert.equal(get("coverage-results").hidden, false);
  assert.equal(select.children.length, 28);
  assert.equal(select.value, "IBR_Fault_v1");
  for (const option of select.children) {
    select.value = option.value;
    select.change();
    assert.equal(body.children.length, 40);
    assert.ok(get("coverage-status").textContent.includes(option.value));
    const playback = option.value === "G4_E18_Chamorro_Event";
    for (const row of body.children) {
      assert.equal(row.dataset.status, playback ? "observed" : "scored");
      assert.match(row.children[2].textContent, /%$/);
      assert.equal(row.children[3].textContent === "—", playback);
      assert.equal(row.children[4].textContent === "—", playback);
    }
    if (option.value === "G1_E1_1_Pure_60Hz") {
      const method = name => body.children.find(row => row.dataset.method === name).children;
      assert.equal(method("Baseline_Passthrough")[3].textContent, "0");
      assert.equal(method("ANF")[3].textContent, "0.002685");
      assert.equal(method("ANF")[4].textContent, "3.635e-5");
    }
    if (option.value === "G3_E13_Impulsive_Outliers") {
      assert.match(get("coverage-status").textContent, /1 of 20,000/);
    }
  }
});
"""
    subprocess.run(["node", "-e", script], check=True, cwd=ROOT)
