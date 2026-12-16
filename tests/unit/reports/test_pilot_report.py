"""Tests for the local, non-ranking pilot report."""

import csv
import json
from typing import Any

import pytest

from openfreqbench.reports.pilot import render_pilot_report

FAMILIES = (
    "steady_sine",
    "frequency_step",
    "frequency_ramp",
    "phase_jump",
    "magnitude_step",
    "gaussian_noise",
    "harmonics",
    "interharmonics",
)
METHODS = ("ZeroCrossing", "EKF_Freq", "IpDFT", "TFT", "RLS", "SOGI_PLL")


def _source(mode: str, *, injection: str = "safe") -> dict[str, Any]:
    cases = []
    results = []
    for family in FAMILIES:
        for method in METHODS:
            eligible = (
                mode == "eligible_only"
                and family == "steady_sine"
                and method == "ZeroCrossing"
            )
            cases.append(
                {
                    "family": family,
                    "scenario_id": f"scenario-{family}",
                    "method": method,
                    "config": {"mode": injection},
                    "implementation": injection,
                    "validation": "NEXT-009",
                    "status": "eligible" if eligible else "excluded",
                    "reason": None if eligible else "No validation for this case.",
                    "expectation": "stationary test",
                    "reference": "60 Hz",
                    "score_window_s": [0.5, 2.0],
                    "coverage_window_s": [0.5, 2.0],
                },
            )
            for seed in (42, 43, 44):
                signal = f"{family}-{seed}" if family == "gaussian_noise" else family
                results.append(
                    {
                        "case": cases[-1],
                        "seed": seed,
                        "effective_config": {"fs": 10000},
                        "meets_coverage": True,
                        "included": eligible,
                        "signal_sha256": signal,
                        "n_score": 15000,
                        "n_valid_score": 15000,
                        "n_coverage": 15000,
                        "n_valid_coverage": 15000,
                        "coverage": 1.0,
                        "rmse_hz": float(seed - 40) / 100,
                        "bias_hz": 0.0,
                        "missing_reason": None,
                        "provenance": "NEXT-009",
                    },
                )
    return {
        "protocol": {
            "id": "OFB-PILOT-TEST",
            "package_version": "test",
            "sample_rate_hz": 10000,
            "seeds": [42, 43, 44],
        },
        "recipe_sha256": "a" * 64,
        "mode": mode,
        "cases": cases,
        "results": results,
    }


def test_report_writes_six_by_eight_matrix_and_distinct_signal_counts(tmp_path) -> None:
    output = tmp_path / "pilot"
    index = render_pilot_report(
        {"eligible": _source("eligible_only"), "exploratory": _source("exploratory")},
        output,
    )
    assert index.is_file()
    rows = list(
        csv.DictReader((output / "results.csv").open(encoding="utf-8", newline="")),
    )
    assert len(rows) == 48
    assert len({row["family"] for row in rows}) == 8
    assert len({row["method"] for row in rows}) == 6
    noise = next(
        row
        for row in rows
        if row["family"] == "gaussian_noise" and row["method"] == "ZeroCrossing"
    )
    sine = next(
        row
        for row in rows
        if row["family"] == "steady_sine" and row["method"] == "ZeroCrossing"
    )
    assert noise["n_seeds"] == "3" and noise["n_unique_signals"] == "3"
    assert sine["n_seeds"] == "3" and sine["n_unique_signals"] == "1"
    assert sine["median_rmse_hz"] == "0.03"
    assert noise["status"] == "excluded" and noise["label"] == "Exploratory only"
    page = index.read_text(encoding="utf-8")
    assert "not ranked" in page.lower()
    assert "not asserted to be independent" in page


def test_all_external_text_is_escaped_and_config_is_available(tmp_path) -> None:
    data = {
        "eligible": _source("eligible_only", injection="<script>alert(1)</script>"),
        "exploratory": _source("exploratory"),
    }
    index = render_pilot_report(data, tmp_path / "escaped")
    html = index.read_text(encoding="utf-8")
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "Configuration" in html
    rows = list(
        csv.DictReader(
            (index.parent / "results.csv").open(encoding="utf-8", newline=""),
        ),
    )
    assert json.loads(rows[0]["configuration"])["declared"] == {
        "mode": "<script>alert(1)</script>",
    }


def test_invalid_inputs_and_existing_output_directory_are_rejected(tmp_path) -> None:
    with pytest.raises(ValueError, match=r"eligible.*exploratory"):
        render_pilot_report({"eligible": _source("eligible_only")}, tmp_path / "bad")
    malformed = _source("eligible_only")
    malformed["results"] = [{"case": {}, "seed": 42}]
    with pytest.raises(ValueError, match=r"malformed result|lacks"):
        render_pilot_report(
            {"eligible": malformed, "exploratory": _source("exploratory")},
            tmp_path / "bad2",
        )
    existing = tmp_path / "already-there"
    existing.mkdir()
    with pytest.raises(FileExistsError):
        render_pilot_report(
            {
                "eligible": _source("eligible_only"),
                "exploratory": _source("exploratory"),
            },
            existing,
        )


def test_recipe_mode_ids_and_duplicates_are_validated(tmp_path) -> None:
    eligible = _source("eligible_only")
    exploratory = _source("exploratory")
    wrong_recipe = {**exploratory, "recipe_sha256": "b" * 64}
    with pytest.raises(ValueError, match="recipe hashes differ"):
        render_pilot_report(
            {"eligible": eligible, "exploratory": wrong_recipe},
            tmp_path / "hash-mismatch",
        )
    wrong_mode = {**exploratory, "mode": "eligible_only"}
    with pytest.raises(ValueError, match="incompatible mode"):
        render_pilot_report(
            {"eligible": eligible, "exploratory": wrong_mode},
            tmp_path / "mode-mismatch",
        )
    crossed = _source("exploratory")
    crossed["results"][0]["case"]["scenario_id"] = "wrong-scenario"  # type: ignore[index]
    with pytest.raises(ValueError, match=r"Crossed scenario ID|crossed or unknown"):
        render_pilot_report(
            {"eligible": eligible, "exploratory": crossed},
            tmp_path / "crossed-id",
        )
    duplicate = _source("eligible_only")
    duplicate["cases"].append(duplicate["cases"][0])  # type: ignore[union-attr]
    with pytest.raises(ValueError, match="Duplicate case identity"):
        render_pilot_report(
            {"eligible": duplicate, "exploratory": exploratory},
            tmp_path / "duplicate",
        )
    duplicate_results = _source("exploratory")
    duplicate_results["results"].append(duplicate_results["results"][0])
    with pytest.raises(ValueError, match="Duplicate seed result"):
        render_pilot_report(
            {"eligible": eligible, "exploratory": duplicate_results},
            tmp_path / "duplicate-seed",
        )


def test_missing_rmse_counts_as_failure_without_losing_coverage_denominator(
    tmp_path,
) -> None:
    eligible = _source("eligible_only")
    matching = [
        row
        for row in eligible["results"]
        if row["case"]["family"] == "steady_sine"
        and row["case"]["method"] == "ZeroCrossing"
    ]
    matching[0]["rmse_hz"] = None
    matching[0]["n_valid_coverage"] = 12000
    matching[0]["coverage"] = 0.8
    index = render_pilot_report(
        {"eligible": eligible, "exploratory": _source("exploratory")},
        tmp_path / "missing-score",
    )
    rows = list(
        csv.DictReader(
            (index.parent / "results.csv").open(encoding="utf-8", newline=""),
        ),
    )
    row = next(
        item
        for item in rows
        if item["family"] == "steady_sine" and item["method"] == "ZeroCrossing"
    )
    assert row["n_failures"] == "1"
    assert row["coverage_valid_samples"] == "42000"
    assert row["coverage_expected_samples"] == "45000"


def test_pilot_report_cli_requires_matching_modes(tmp_path) -> None:
    from typer.testing import CliRunner

    from openfreqbench.cli.app import app

    eligible = tmp_path / "eligible.json"
    exploratory = tmp_path / "exploratory.json"
    eligible.write_text(json.dumps(_source("eligible_only")), encoding="utf-8")
    exploratory.write_text(json.dumps(_source("exploratory")), encoding="utf-8")
    output = tmp_path / "report"
    invoke = CliRunner().invoke
    args = ["pilot", "report", str(eligible), str(exploratory), "-o", str(output)]
    failure = invoke(app, [*args[:3], str(eligible), *args[4:]])
    assert failure.exit_code == 1 and not output.exists()
    actual = invoke(app, args)
    assert actual.exit_code == 0, actual.output
    assert (output / "index.html").is_file() and (output / "results.csv").is_file()
    assert invoke(app, args).exit_code == 1
