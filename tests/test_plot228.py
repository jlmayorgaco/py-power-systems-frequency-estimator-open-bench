"""Pruebas de figuras de #228 con datos sintéticos."""

import csv

import numpy as np
import pytest
from scripts.plot228 import CASES, load_summary, render


def test_figures_and_missing_values(tmp_path):
    study = tmp_path / "study"
    (study / "traces").mkdir(parents=True)
    fields = (
        "nominal",
        "case",
        "blocks",
        "eligible",
        "coverage_plain",
        "coverage_type3",
        "coverage_shared",
        "rmse_plain_hz",
        "rmse_type3_hz",
        "peak_plain_hz",
        "peak_type3_hz",
        "dropout_plain",
        "dropout_type3",
    )
    with (study / "summary.csv").open("w", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for n in (50, 60):
            for case in CASES:
                writer.writerow(
                    dict(
                        zip(
                            fields,
                            (
                                n,
                                case,
                                60,
                                60,
                                0.95,
                                0.9,
                                0.85,
                                0.1,
                                "" if case == "dropout" else 0.2,
                                0.5,
                                0.6,
                                0,
                                1,
                            ),
                            strict=True,
                        ),
                    ),
                )
    t = np.arange(6000) / 10000
    ref = np.full(t.size, 60.0)
    ref[(t >= 0.2) & (t < 0.3)] = np.nan
    valid = np.isfinite(ref)
    np.savez(
        study / "traces" / "60_dropout.npz",
        t=t,
        v=np.sin(2 * np.pi * 60 * t),
        ref=ref,
        plain=ref,
        type3=ref,
        valid_plain=valid,
        valid_type3=valid,
    )
    render(study)
    for name in ("comparacion", "cobertura", "recuperacion", "entrega_sin_senal"):
        for ext in ("png", "pdf"):
            assert (study / "figuras228" / f"{name}.{ext}").stat().st_size > 1000


def test_duplicate_summary_rejected(tmp_path):
    (tmp_path / "summary.csv").write_text(
        "nominal,case\n50,tone\n50,tone\n",
        encoding="utf8",
    )
    with pytest.raises(ValueError, match="duplicado"):
        load_summary(tmp_path)
