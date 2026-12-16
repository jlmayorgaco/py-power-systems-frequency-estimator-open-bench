"""Integration tests for offline P03 style sensitivity reporting."""

import csv

import pytest

from openfreqbench.reports.sensitivity import (
    SensitivityObservation,
    build_sensitivity_tables,
    write_sensitivity_report,
)


def _row(
    method: str,
    seed: int,
    rmse: float | None,
    *,
    failed: bool = False,
    policy: str = "fixed",
    weight: float | None = 1.0,
    fingerprint: str = "predictions-v1",
    window: str = "event",
    scenario: str = "case",
    protocol: str = "default",
) -> SensitivityObservation:
    return SensitivityObservation(
        "confirmatory",
        scenario,
        1.0,
        method,
        window,
        seed,
        rmse,
        100 if rmse is not None else 0,
        100,
        failed,
        fingerprint,
        policy,  # type: ignore[arg-type]
        weight,
        f"signal-{seed}",
        protocol,
    )


def test_missing_scores_are_not_zero_and_rankings_show_rule_inversion() -> None:
    rows = [
        *[_row("A", seed, 0.6, failed=False) for seed in (1, 2)],
        _row("B", 1, 0.2, failed=True),
        _row("B", 2, None, failed=True),
    ]
    cells, rankings = build_sensitivity_tables(rows)
    b = next(cell for cell in cells if cell["method"] == "B")
    assert b["mean_rmse_hz"] == 0.2
    assert b["status"] == "insufficient_support"
    # A second complete realization makes the failure-first ranking available.
    cells, rankings = build_sensitivity_tables(
        [
            *_row_pair("A", (0.6, 0.6), (False, False)),
            *_row_pair("B", (0.2, 0.2), (True, True)),
        ],
    )
    orders = {
        rule: [
            row["method"]
            for row in sorted(
                (r for r in rankings if r["rule"] == rule),
                key=lambda r: int(str(r["rank"])),
            )
        ]
        for rule in ("rmse_only", "failure_then_rmse")
    }
    assert orders["rmse_only"] == ["B", "A"]
    assert orders["failure_then_rmse"] == ["A", "B"]


def _row_pair(
    method: str,
    values: tuple[float, float],
    failures: tuple[bool, bool],
) -> list[SensitivityObservation]:
    return [
        _row(method, seed, value, failed=failure)
        for seed, value, failure in zip((1, 2), values, failures, strict=True)
    ]


def test_protocol_fingerprint_mismatch_blocks_rule_attribution() -> None:
    with pytest.raises(ValueError, match="Prediction fingerprint differs"):
        build_sensitivity_tables(
            [
                _row("A", 1, 0.2, fingerprint="hash-a"),
                _row("A", 1, 0.2, fingerprint="hash-b", protocol="alternate-rule"),
            ],
        )


def test_protocol_change_reuses_saved_predictions_and_exports_derived_delta(
    tmp_path,
) -> None:
    rows = [
        _row("A", 1, 0.2, protocol="strict"),
        _row("A", 2, 0.3, protocol="strict"),
        _row("A", 1, 0.25, protocol="permissive"),
        _row("A", 2, 0.35, protocol="permissive"),
    ]
    write_sensitivity_report(rows, tmp_path)
    protocol_rows = list(
        csv.DictReader(
            (tmp_path / "sensitivity_protocol_differences.csv").open(
                encoding="utf-8",
                newline="",
            ),
        ),
    )
    assert len(protocol_rows) == 1
    assert float(protocol_rows[0]["mean_delta_b_minus_a_hz"]) == pytest.approx(-0.05)


def test_oracle_tuned_and_unknown_weights_are_excluded() -> None:
    rows = [
        _row("fixed", 1, 0.2),
        _row("tuned", 1, 0.1, policy="tuned"),
        _row("oracle", 1, 0.05, policy="oracle"),
        _row("unknown", 1, 0.08, weight=None),
    ]
    cells, _ = build_sensitivity_tables(rows)
    assert all(row["status"] == "insufficient_support" for row in cells)
    assert next(row for row in cells if row["method"] == "tuned")["exclusions"]
    assert next(row for row in cells if row["method"] == "oracle")["exclusions"]


def test_report_exports_paired_differences_hypotheses_and_seeds(tmp_path) -> None:
    rows = [
        *_row_pair("A", (0.3, 0.4), (False, False)),
        *_row_pair("B", (0.2, 0.3), (False, False)),
    ]
    paths = write_sensitivity_report(
        rows,
        tmp_path,
        hypotheses=("A is less accurate than B",),
    )
    cells = list(csv.DictReader(paths.cells_csv.open(encoding="utf-8", newline="")))
    assert cells and all("seeds" in row for row in cells)
    pairs_path = tmp_path / "sensitivity_paired_differences.csv"
    pairs = list(csv.DictReader(pairs_path.open(encoding="utf-8", newline="")))
    assert len(pairs) == 1
    assert pairs[0]["n_pairs"] == "2"
    assert float(pairs[0]["mean_delta_a_minus_b_hz"]) == pytest.approx(0.1, abs=1e-8)
    html = paths.report_html.read_text(encoding="utf-8")
    assert "A is less accurate than B" in html
    assert "confirmatory only" in html


def test_report_exports_paired_ibr_control_contrasts(tmp_path) -> None:
    rows = [
        _row("EKF", 1, 0.2, scenario="control_nominal"),
        _row("EKF", 2, 0.3, scenario="control_nominal"),
        _row("EKF", 1, 0.5, scenario="IBR_ringdown"),
        _row("EKF", 2, 0.6, scenario="IBR_ringdown"),
    ]
    write_sensitivity_report(rows, tmp_path)
    contrast = list(
        csv.DictReader(
            (tmp_path / "sensitivity_ibr_contrasts.csv").open(
                encoding="utf-8",
                newline="",
            ),
        ),
    )
    assert len(contrast) == 1
    assert contrast[0]["n_pairs"] == "2"
    assert float(contrast[0]["mean_delta_ibr_minus_control_hz"]) == pytest.approx(0.3)
