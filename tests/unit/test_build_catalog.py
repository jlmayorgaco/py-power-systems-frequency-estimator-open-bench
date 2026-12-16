"""Offline checks for the generated researcher catalog and its progressive filter."""

from __future__ import annotations

import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/build_catalog.py"
DATA = ROOT / "docs/guide/assets/catalog.json"


def test_catalog_matches_registries_and_recipe() -> None:
    module = runpy.run_path(str(SCRIPT))
    first = module["build_catalog"]()
    assert first == module["build_catalog"]()
    assert json.loads(DATA.read_text(encoding="utf-8")) == first
    methods = {entry["id"] for entry in first["methods"]}
    scenarios = {entry["id"] for entry in first["scenarios"]}
    assert methods == set(module["EstimatorRegistry"].list_names())
    assert scenarios == set(module["ScenarioRegistry"].list_names())
    entries = [*first["methods"], *first["scenarios"], first["field"]]
    assert len({entry["id"] for entry in entries}) == len(entries)
    assert all((ROOT / entry["source"]).is_file() for entry in entries)


def test_study_and_field_contract_are_distinct() -> None:
    catalog = json.loads(DATA.read_text(encoding="utf-8"))
    paired = catalog["paired_study"]
    assert set(paired["methods"]) == {"EKF_Freq", "ZeroCrossing"}
    assert paired["scenario"] == "IBR_Fault_v1"
    assert paired["engine"] == "python"
    assert {
        m["id"] for m in catalog["methods"] if m["status"] == "paired study"
    } == set(
        paired["methods"],
    )
    assert {s["id"] for s in catalog["scenarios"] if s["status"] == "paired study"} == {
        paired["scenario"],
    }
    assert catalog["field"]["command"] == "ofb pmu <CSV>"
    assert catalog["field"]["kind"] == "field"


def test_generated_page_and_json_are_current() -> None:
    subprocess.run([sys.executable, str(SCRIPT), "--check"], cwd=ROOT, check=True)


@pytest.mark.skipif(
    shutil.which("node") is None,
    reason="Node is optional for filter tests",
)
def test_browser_filter_and_empty_state() -> None:
    script = r"""
const assert = require('node:assert/strict');
const path = require('node:path');
const entries = [
  {textContent:'EKF_Freq Kalman', dataset:{kind:'method'}},
  {textContent:'IBR_Fault_v1 synthetic', dataset:{kind:'scenario'}}
];
const handlers = {};
const elements = {
  'catalog-controls': {hidden:true},
  'catalog-query': {value:'', addEventListener:(name, fn)=>handlers.query=fn},
  'catalog-kind': {value:'all', addEventListener:(name, fn)=>handlers.kind=fn},
  'catalog-count': {},
  'catalog-entries': {querySelectorAll:()=>entries}
};
global.document = {getElementById: id=>elements[id]};
require(path.resolve('docs/guide/assets/catalog.js'));
assert.equal(elements['catalog-controls'].hidden, false);
assert.equal(elements['catalog-count'].textContent, '2 of 2 entries shown.');
elements['catalog-query'].value = 'ekf'; handlers.query();
assert.equal(entries[0].hidden, false); assert.equal(entries[1].hidden, true);
elements['catalog-kind'].value = 'scenario'; handlers.kind();
assert.equal(elements['catalog-count'].textContent, 'No matching entries.');
assert.ok(entries.every(entry=>entry.hidden));
elements['catalog-query'].value = 'fault'; handlers.query();
assert.equal(entries[1].hidden, false);
"""
    subprocess.run(["node", "-e", script], cwd=ROOT, check=True)
