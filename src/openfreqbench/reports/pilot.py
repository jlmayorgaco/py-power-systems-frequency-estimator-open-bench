"""Offline, exploratory-safe HTML and CSV report for the six by eight pilot."""

from __future__ import annotations

from collections import defaultdict
import csv
import hashlib
from html import escape
import json
import math
from pathlib import Path
from statistics import median
from typing import Any

_METHODS = ("ZeroCrossing", "EKF_Freq", "IpDFT", "TFT", "RLS", "SOGI_PLL")
_FAMILIES = (
    "steady_sine",
    "frequency_step",
    "frequency_ramp",
    "phase_jump",
    "magnitude_step",
    "gaussian_noise",
    "harmonics",
    "interharmonics",
)
_RESULT_FIELDS = (
    "family",
    "scenario_id",
    "method",
    "status",
    "label",
    "median_rmse_hz",
    "median_coverage",
    "coverage_valid_samples",
    "coverage_expected_samples",
    "rmse_unit",
    "coverage_unit",
    "n_seeds",
    "n_unique_signals",
    "n_failures",
    "exclusion_reason",
    "configuration",
    "implementations",
    "validation",
    "expectation",
    "reference",
    "score_window_s",
    "coverage_window_s",
    "signal_sha256_values",
    "package_version",
    "recipe_sha256",
)


def _validate_source(source: object, name: str) -> dict[str, Any]:
    if not isinstance(source, dict):
        raise ValueError(f"{name} source must be a JSON object")
    if not isinstance(source.get("protocol"), dict):
        raise ValueError(f"{name} source is missing protocol metadata")
    if not isinstance(source.get("cases"), list) or not isinstance(
        source.get("results"),
        list,
    ):
        raise ValueError(f"{name} source must contain cases and results lists")
    expected_mode = "eligible_only" if name == "eligible" else "exploratory"
    if source.get("mode") != expected_mode:
        raise ValueError(f"{name} source has incompatible mode")
    recipe = source.get("recipe_sha256")
    if (
        not isinstance(recipe, str)
        or len(recipe) != 64
        or set(recipe) - set("0123456789abcdef")
    ):
        raise ValueError(f"{name} source has invalid recipe SHA-256")
    for case in source["cases"]:
        if not isinstance(case, dict) or not all(
            key in case for key in ("family", "scenario_id", "method")
        ):
            raise ValueError(f"{name} source contains a malformed case")
    for result in source["results"]:
        if not isinstance(result, dict) or not isinstance(result.get("case"), dict):
            raise ValueError(f"{name} source contains a malformed result")
        if not all(
            key in result for key in ("seed", "signal_sha256", "coverage", "rmse_hz")
        ):
            raise ValueError(
                f"{name} result lacks seed, signal hash, coverage, or RMSE",
            )
        if type(result["seed"]) is not int or result["seed"] < 0:
            raise ValueError(f"{name} source contains an invalid seed")
        for key in ("coverage", "rmse_hz"):
            value = result[key]
            if value is not None and (
                isinstance(value, bool)
                or not isinstance(value, int | float)
                or not math.isfinite(value)
            ):
                raise ValueError(f"{name} source contains nonfinite {key}")
    return source


def _clean(value: Any) -> str:
    """Serialize a possibly nested value as plain text for escaped HTML/CSV."""
    if value is None:
        return ""
    if isinstance(value, dict | list | tuple):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)
    return str(value)


def _case_index(source: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    indexed: dict[tuple[str, str], dict[str, Any]] = {}
    for case in source["cases"]:
        key = (str(case["family"]), str(case["method"]))
        if key in indexed:
            raise ValueError(f"Duplicate case identity for {key}")
        indexed[key] = case
    return indexed


def _result_index(
    source: dict[str, Any],
    cases: dict[tuple[str, str], dict[str, Any]],
) -> dict[tuple[str, str], list[dict[str, Any]]]:
    indexed: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for result in source["results"]:
        case = result["case"]
        key = (str(case["family"]), str(case["method"]))
        if key not in cases or case.get("scenario_id") != cases[key].get("scenario_id"):
            raise ValueError(f"Result has a crossed or unknown case identity for {key}")
        planned_seeds = source["protocol"].get("seeds")
        if isinstance(planned_seeds, list) and result["seed"] not in planned_seeds:
            raise ValueError(f"Result seed is absent from protocol plan for {key}")
        indexed[key].append(result)
    for key, group in indexed.items():
        seeds = [row["seed"] for row in group]
        if len(seeds) != len(set(seeds)):
            raise ValueError(f"Duplicate seed result for {key}")
    return indexed


def _build_rows(data: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not isinstance(data, dict) or set(data) < {"eligible", "exploratory"}:
        raise ValueError("data must provide 'eligible' and 'exploratory' sources")
    eligible = _validate_source(data["eligible"], "eligible")
    exploratory = _validate_source(data["exploratory"], "exploratory")
    if eligible["recipe_sha256"] != exploratory["recipe_sha256"]:
        raise ValueError("Eligible and exploratory recipe hashes differ")
    if eligible["protocol"].get("id") != exploratory["protocol"].get("id"):
        raise ValueError("Eligible and exploratory protocol IDs differ")
    eligible_cases = _case_index(eligible)
    exploratory_cases = _case_index(exploratory)
    if set(eligible_cases) != set(exploratory_cases):
        raise ValueError("Eligible and exploratory case IDs differ")
    for key in eligible_cases:
        if eligible_cases[key].get("scenario_id") != exploratory_cases[key].get(
            "scenario_id",
        ):
            raise ValueError(f"Crossed scenario ID for {key}")
    eligible_results = _result_index(
        {
            **eligible,
            "results": [
                result
                for result in eligible["results"]
                if result.get("included") is True
                and result["case"].get("status") == "eligible"
            ],
        },
        eligible_cases,
    )
    exploratory_results = _result_index(exploratory, exploratory_cases)
    rows: list[dict[str, Any]] = []
    family_signal_hashes: dict[str, set[str]] = defaultdict(set)
    for result in (*eligible["results"], *exploratory["results"]):
        family = str(result["case"]["family"])
        fingerprint = result.get("signal_sha256")
        if isinstance(fingerprint, str) and fingerprint:
            family_signal_hashes[family].add(fingerprint)

    for family in _FAMILIES:
        for method in _METHODS:
            key = family, method
            case = eligible_cases.get(key) or exploratory_cases.get(key)
            if case is None:
                rows.append(
                    {
                        "family": family,
                        "scenario_id": "",
                        "method": method,
                        "status": "excluded",
                        "label": "Not run",
                        "median_rmse_hz": "",
                        "median_coverage": "",
                        "coverage_valid_samples": 0,
                        "coverage_expected_samples": 0,
                        "rmse_unit": "Hz",
                        "coverage_unit": "fraction",
                        "n_seeds": 0,
                        "n_unique_signals": len(
                            family_signal_hashes.get(family, set()),
                        ),
                        "n_failures": 0,
                        "exclusion_reason": "No case metadata provided",
                        "configuration": "",
                        "implementations": "",
                        "validation": "",
                        "expectation": "",
                        "reference": "",
                        "score_window_s": "",
                        "coverage_window_s": "",
                        "signal_sha256_values": "",
                        "package_version": _clean(
                            eligible["protocol"].get("package_version"),
                        ),
                        "recipe_sha256": _clean(eligible.get("recipe_sha256")),
                    },
                )
                continue

            selected = eligible_results.get(key, [])
            label = "Eligible"
            status = "eligible"
            if not selected:
                case = exploratory_cases.get(key, case)
                selected = exploratory_results.get(key, [])
                label = "Exploratory only"
                status = "excluded"
            if not selected:
                label = "Excluded"
                status = "excluded"

            scores = [
                float(row["rmse_hz"])
                for row in selected
                if row.get("rmse_hz") is not None
            ]
            coverages = [
                float(row["coverage"])
                for row in selected
                if row.get("coverage") is not None
            ]
            coverage_expected = sum(
                int(row.get("n_coverage", 0) or 0) for row in selected
            )
            coverage_valid = sum(
                int(row.get("n_valid_coverage", 0) or 0) for row in selected
            )
            hashes = sorted(
                {
                    str(row["signal_sha256"])
                    for row in selected
                    if row.get("signal_sha256")
                },
            )
            failures = sum(
                row.get("rmse_hz") is None
                or not row.get("meets_coverage", True)
                or bool(row.get("missing_reason"))
                or bool(row.get("failed", False))
                for row in selected
            )
            reason = case.get("reason") or case.get("missing_reason") or ""
            rows.append(
                {
                    "family": family,
                    "scenario_id": case.get("scenario_id", ""),
                    "method": method,
                    "status": status,
                    "label": label,
                    "median_rmse_hz": float(median(scores)) if scores else "",
                    "median_coverage": float(median(coverages)) if coverages else "",
                    "coverage_valid_samples": coverage_valid,
                    "coverage_expected_samples": coverage_expected,
                    "rmse_unit": "Hz",
                    "coverage_unit": "fraction",
                    "n_seeds": len({row["seed"] for row in selected}),
                    "n_unique_signals": len(family_signal_hashes.get(family, set())),
                    "n_failures": failures,
                    "exclusion_reason": reason if status == "excluded" else "",
                    "configuration": _clean(
                        {
                            "declared": case.get("config", {}),
                            "effective_by_seed": [
                                {
                                    "seed": result["seed"],
                                    "config": result.get("effective_config", {}),
                                }
                                for result in selected
                            ],
                        },
                    ),
                    "implementations": _clean(case.get("implementation", "")),
                    "validation": _clean(case.get("validation", "")),
                    "expectation": _clean(case.get("expectation", "")),
                    "reference": _clean(case.get("reference", "")),
                    "score_window_s": _clean(case.get("score_window_s", "")),
                    "coverage_window_s": _clean(case.get("coverage_window_s", "")),
                    "signal_sha256_values": ";".join(hashes),
                    "package_version": _clean(
                        eligible["protocol"].get("package_version"),
                    ),
                    "recipe_sha256": _clean(eligible.get("recipe_sha256")),
                },
            )
    metadata = {
        "eligible_protocol": eligible["protocol"],
        "exploratory_protocol": exploratory["protocol"],
        "eligible_recipe_sha256": eligible.get("recipe_sha256"),
        "exploratory_recipe_sha256": exploratory.get("recipe_sha256"),
        "eligible_mode": eligible.get("mode"),
        "exploratory_mode": exploratory.get("mode"),
        "families": list(_FAMILIES),
        "methods": list(_METHODS),
        "signal_counts_by_family": {
            family: len(family_signal_hashes.get(family, set())) for family in _FAMILIES
        },
        "interpretation": "Descriptive pilot only. Seed rows can reuse identical signal SHA-256 values and are not asserted to be independent.",
    }
    return rows, metadata


def render_pilot_report(data: dict[str, Any], output: Path) -> Path:
    """Render a new standalone 6x8 pilot report directory and return its index.

    Eligible cells use the eligible-only source. Other cells use exploratory
    measurements only when available and remain visibly excluded from ranking.
    All supplied strings are treated as untrusted text and HTML-escaped.
    """
    rows, metadata = _build_rows(data)
    destination = Path(output)
    destination.mkdir(parents=True, exist_ok=False)
    csv_path = destination / "results.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=_RESULT_FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    input_fingerprint = hashlib.sha256(
        json.dumps(
            data,
            sort_keys=True,
            allow_nan=False,
        ).encode(),
    ).hexdigest()
    rows_by_family = {
        family: [row for row in rows if row["family"] == family] for family in _FAMILIES
    }
    head = "".join(f"<th scope='col'>{escape(method)}</th>" for method in _METHODS)
    body = []
    for family in _FAMILIES:
        cells = []
        for row in rows_by_family[family]:
            value = (
                "—"
                if row["median_rmse_hz"] == ""
                else f"{float(row['median_rmse_hz']):.6g} Hz"
            )
            cov = (
                "—"
                if row["median_coverage"] == ""
                else f"{100 * float(row['median_coverage']):.2f}%"
            )
            label = escape(str(row["label"]))
            title = escape(
                " | ".join(
                    str(row[field])
                    for field in (
                        "exclusion_reason",
                        "configuration",
                        "implementations",
                        "validation",
                        "expectation",
                        "reference",
                        "score_window_s",
                        "coverage_window_s",
                    )
                    if row[field]
                ),
            )
            cells.append(
                f"<td class='status-{escape(str(row['status']))}' title='{title}'><strong>{value}</strong>"
                f"<span>{label}</span><small>coverage {cov}; seeds {int(row['n_seeds'])}; "
                f"unique signals {int(row['n_unique_signals'])}; failures {int(row['n_failures'])}</small></td>",
            )
        body.append(f"<tr><th scope='row'>{escape(family)}</th>{''.join(cells)}</tr>")
    detail_rows = []
    for row in rows:
        detail_rows.append(
            "<tr>"
            + "".join(
                f"<td>{escape(_clean(row[field]))}</td>"
                for field in (
                    "family",
                    "scenario_id",
                    "method",
                    "label",
                    "exclusion_reason",
                    "configuration",
                    "implementations",
                    "validation",
                    "expectation",
                    "reference",
                    "score_window_s",
                    "coverage_window_s",
                    "signal_sha256_values",
                )
            )
            + "</tr>",
        )
    metadata_text = escape(
        json.dumps(metadata, ensure_ascii=False, indent=2, allow_nan=False),
    )
    html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>OpenFreqBench · 6x8 pilot</title><style>
:root{{color-scheme:light;--ink:#152536;--muted:#526779;--line:#ccd7df;--bg:#f4f7f9;--eligible:#e5f3eb;--explore:#fff3d7;--excluded:#f5e9e9}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,sans-serif}}
main{{max-width:1600px;margin:auto;padding:2rem}}h1{{margin:.2rem 0;font-size:2rem}}h2{{margin-top:2rem}}.lede{{max-width:78ch;color:var(--muted)}}
.meta{{padding:1rem;background:white;border:1px solid var(--line);border-radius:10px;overflow-wrap:anywhere}}.matrix-wrap{{overflow:auto;border:1px solid var(--line);border-radius:10px;background:white}}
table{{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}}th,td{{padding:.65rem;border:1px solid var(--line);text-align:left;vertical-align:top}}thead th{{background:#eaf0f4;position:sticky;top:0;z-index:1}}tbody th{{white-space:nowrap;background:#f5f7f9}}td{{min-width:150px}}td span,td small{{display:block;color:var(--muted);font-size:.78rem}}.status-eligible{{background:var(--eligible)}}.status-excluded{{background:var(--explore)}}.status-excluded span{{font-weight:600}}.legend{{display:flex;gap:1rem;flex-wrap:wrap}}.swatch{{padding:.25rem .55rem;border:1px solid var(--line);border-radius:5px}}.details{{overflow:auto;max-height:32rem;background:white;border:1px solid var(--line)}}.details td{{min-width:120px;max-width:32rem;overflow-wrap:anywhere}}code,pre{{overflow-wrap:anywhere;white-space:pre-wrap}}
@media(max-width:700px){{main{{padding:1rem}}h1{{font-size:1.5rem}}}}
</style></head><body><main><header><p>OpenFreqBench · Local pilot report</p><h1>Six estimators x eight scenario families</h1>
<p class="lede">Median per-seed RMSE is reported in hertz with coverage and the actual number of seeds. Exploratory cells remain labeled and are not ranked. Repeated seeds can share the same signal; the signal SHA-256 count is shown and independence is not assumed.</p>
<p class="meta">Input recipe fingerprint: <code>{input_fingerprint}</code><br>Eligible protocol: <code>{escape(_clean(metadata['eligible_protocol'].get('id')))}</code>; exploratory protocol: <code>{escape(_clean(metadata['exploratory_protocol'].get('id')))}</code></p></header>
<p class="legend"><span class="swatch" style="background:var(--eligible)">Eligible measurement</span><span class="swatch" style="background:var(--explore)">Exploratory / excluded; no ranking</span><span class="swatch">Hover a cell for configuration, validation, windows, and exclusion reason.</span></p>
<section class="matrix-wrap"><table aria-label="Median RMSE matrix by scenario family and estimator"><thead><tr><th scope="col">Family · RMSE (Hz) · coverage</th>{head}</tr></thead><tbody>{''.join(body)}</tbody></table></section>
<h2>Case details and exclusions</h2><div class="details"><table><thead><tr>{''.join(f'<th>{escape(label)}</th>' for label in ('Family','Scenario','Method','Status','Exclusion reason','Configuration','Implementation','Validation','Expectation','Reference','Score window [s]','Coverage window [s]','Signal SHA-256 values'))}</tr></thead><tbody>{''.join(detail_rows)}</tbody></table></div>
<h2>Protocol and signal identity</h2><pre class="meta">{metadata_text}</pre><p>Output table: <a href="results.csv">results.csv</a>. No aggregate ranking or independence claim is made.</p>
</main></body></html>"""
    index_path = destination / "index.html"
    index_path.write_text(html, encoding="utf-8")
    return index_path
