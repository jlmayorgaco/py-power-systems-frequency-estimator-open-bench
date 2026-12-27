"""Generate the checked-in researcher catalog from registries and the paired recipe."""

from __future__ import annotations

import argparse
import inspect
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from openfreqbench.estimators.registry import EstimatorRegistry  # noqa: E402
from openfreqbench.io.recipes import load_recipe  # noqa: E402
from openfreqbench.scenarios.registry import ScenarioRegistry  # noqa: E402

RECIPE = "src/openfreqbench/recipes/paired_ibr.yaml"
JSON_PATH = "docs/guide/assets/catalog.json"
PAGE_PATH = "docs/guide/catalog.md"
START = "<!-- catalog:start -->"
END = "<!-- catalog:end -->"
VALIDITY_NOTE = (
    "Published results use validity_policy=legacy-v1, whose mask can include "
    "samples without an in-band estimate. Compare coverage. The optional "
    "in-band-v1 withdraws many of them, not all (#304)."
)
LIMITATIONS = {
    **dict.fromkeys(("FFTPeak", "IpDFT", "RDFT", "WLS"), VALIDITY_NOTE),
    "LKF": (
        "After a frequency step the output follows the mean frequency since "
        "reset, so response time grows with the time since reset (#295)."
    ),
    "RLS": (
        "The default has a long start-up error that is marked valid. On synthetic "
        "60 Hz tones at 50 dB it stayed above 0.5 Hz for 2.17 to 7.85 s, or 0.16 "
        "to 0.43 s if the record started at a zero crossing. The default 0.10 s "
        "warm-up of the metrics does not exclude it. startup_policy=measured-v1 "
        "left at most 0.14 Hz between 300 and 800 ms (#342)."
    ),
}
EVIDENCE = {
    "EKF_Freq": "docs/next/validation/ekf_freq.md",
    "RLS": "docs/next/PUNTO342.md",
}
REPO = "https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/main/"


def source_path(cls: type) -> str:
    """Return a portable repository path for a registered class."""
    path = inspect.getsourcefile(cls)
    if path is None:
        raise ValueError(f"No source for {cls}")
    return Path(path).resolve().relative_to(ROOT).as_posix()


def build_catalog() -> dict:
    """Read metadata without constructing estimators or loading model weights."""
    plan = load_recipe(ROOT / RECIPE, engine="python", workers=1)
    methods = []
    for name in EstimatorRegistry.list_names():
        cls = EstimatorRegistry.get(name)
        spec = cls.SPEC
        scaffold = EstimatorRegistry.is_scaffold(name)
        paired = name in {method.id for method in plan.methods}
        methods.append(
            {
                "id": name,
                "kind": "method",
                "family": spec.family,
                "input": (
                    "three-phase voltage" if spec.is_three_phase else "voltage samples"
                ),
                "status": (
                    "paired study"
                    if paired
                    else "scaffold" if scaffold else "matrix run"
                ),
                "source": source_path(cls),
                "latency": spec.latency_type,
                "nominal_hz": spec.nominal_freq_hz,
                "dependencies": (
                    "PyTorch and a compatible frequency checkpoint"
                    if name == "PI_GRU"
                    else "Python package dependencies"
                ),
                "evidence": EVIDENCE.get(name),
                "limitation": (
                    "Default variant in the 60 Hz IBR paired study."
                    if paired
                    else (
                        "No runnable implementation."
                        if scaffold
                        else LIMITATIONS.get(
                            name,
                            "Check coverage before comparing scores across methods.",
                        )
                    )
                ),
            },
        )
    scenarios = []
    for name in ScenarioRegistry.list_names():
        cls = ScenarioRegistry.get(name)
        external = name == "G4_E18_Chamorro_Event"
        paired = name == plan.scenario_id
        scenarios.append(
            {
                "id": name,
                "kind": "scenario",
                "family": "playback" if external else "synthetic",
                "input": "external playback" if external else "generated signal",
                "status": (
                    "paired study"
                    if paired
                    else ("observed only" if external else "matrix run")
                ),
                "source": source_path(cls),
                "limitation": (
                    "Only the declared paired methods and recipe are supported by the study CLI."
                    if paired
                    else (
                        "Case 7 replay has no frequency reference. Supply the simulation CSV."
                        if external
                        else "One representative matrix case per trial."
                    )
                ),
            },
        )
    return {
        "schema_version": 1,
        "methods": methods,
        "scenarios": scenarios,
        "paired_study": {
            "scenario": plan.scenario_id,
            "methods": [m.id for m in plan.methods],
            "engine": "python",
            "recipe": RECIPE,
            "command": "ofb study run --engine python --runs 2 --workers 1 -o study-example",
        },
        "field": {
            "id": "KIOS-PMU1",
            "kind": "field",
            "input": "50 Hz PMU CSV",
            "status": "field comparison",
            "source": "src/openfreqbench/io/field_pmu.py",
            "limitation": "Phase-derived and instrument frequency agreement without ground truth.",
            "command": "ofb pmu <CSV>",
        },
    }


def render_entries(catalog: dict) -> str:
    """Render an accessible list that remains available without JavaScript."""
    from html import escape

    lines = []
    for entry in [*catalog["methods"], *catalog["scenarios"], catalog["field"]]:
        title = escape(entry["id"])
        kind = escape(entry["kind"])
        status = escape(entry["status"])
        source = escape(REPO + entry["source"], quote=True)
        description = escape(entry["limitation"])
        detail = escape(entry["input"])
        family = escape(entry.get("family", "field"))
        evidence = entry.get("evidence")
        label = "Validation" if "/validation/" in (evidence or "") else "Evidence"
        evidence_link = (
            f' <a href="{escape(REPO + evidence, quote=True)}">{label}</a>'
            if evidence
            else ""
        )
        lines.append(
            f'<li data-catalog-entry data-kind="{kind}"><strong>{title}</strong> '
            f"<span>{family} · {status} · {detail}</span> {description} "
            f'<a href="{source}">Source</a>{evidence_link}</li>',
        )
    return '<ul id="catalog-entries">\n' + "\n".join(lines) + "\n</ul>"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Fail if generated files differ",
    )
    args = parser.parse_args()
    catalog = build_catalog()
    ids = [
        e["id"] for e in [*catalog["methods"], *catalog["scenarios"], catalog["field"]]
    ]
    if len(ids) != len(set(ids)):
        raise ValueError("Catalog IDs must be unique")
    encoded = json.dumps(catalog, indent=2, ensure_ascii=False) + "\n"
    page = (ROOT / PAGE_PATH).read_text(encoding="utf-8")
    before, rest = page.split(START, 1)
    _, after = rest.split(END, 1)
    expected_page = before + START + "\n" + render_entries(catalog) + "\n" + END + after
    if args.check:
        if (
            not (ROOT / JSON_PATH).exists()
            or (ROOT / JSON_PATH).read_text(encoding="utf-8") != encoded
            or page != expected_page
        ):
            print("Catalog drift. Run python scripts/build_catalog.py", file=sys.stderr)
            return 1
    else:
        (ROOT / JSON_PATH).write_text(encoded, encoding="utf-8", newline="\n")
        (ROOT / PAGE_PATH).write_text(expected_page, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
