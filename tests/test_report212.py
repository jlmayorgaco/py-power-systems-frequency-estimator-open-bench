"""Tests del informe offline 212."""

import csv
import json

import numpy as np
import pytest
from scripts.report212 import ARMS, METHODS, index_summary, number, render


def test_number_and_duplicate():
    assert number(None) == "—"
    assert number("nan") == "—"
    assert number(1.25, 2) == "1,25"
    row = dict(nominal="50", slope="0", noise="clean", method="UKF", arm="default")
    with pytest.raises(ValueError, match="Duplicate"):
        index_summary([row, row])


def test_report(tmp_path):
    study, output = tmp_path / "study", tmp_path / "out"
    study.mkdir()
    (study / "traces").mkdir()
    rows = []
    for method in METHODS:
        for arm in ARMS:
            rows.append(
                dict(
                    nominal=50,
                    slope=0,
                    noise="clean",
                    method=method,
                    arm=arm,
                    blocks=60,
                    eligible=60,
                    coverage=1,
                    rmse_hz=0.1,
                    peak_hz=0.4,
                    settled=55,
                    settling_ms=12,
                    amp_bias_pu=0.01,
                    amp_ripple_pu=0.02,
                    frequency_ripple_hz=0.03,
                ),
            )
    with (study / "summary.csv").open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    pairs = [
        dict(
            nominal=50,
            slope=0,
            noise="clean",
            method=m,
            arm="rms",
            baseline="default",
            eligible=60,
            delta_hz=-0.1,
            lo_hz=-0.2,
            hi_hz=0,
        )
        for m in METHODS
    ]
    with (study / "pairs.csv").open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=pairs[0])
        writer.writeheader()
        writer.writerows(pairs)
    (study / "selected.json").write_text(
        json.dumps({m: dict(q=1, r=2) for m in METHODS}),
        encoding="utf8",
    )
    np.savez(
        study / "traces" / "50_0_clean_512600.npz",
        reference=np.full(5000, 50.0),
        frequency=np.full((3, 4, 5000), 50.0),
        amplitude_used=np.ones((3, 4, 5000)),
    )
    render(study, output)
    for name in ("error", "contrastes", "traza"):
        assert (output / (name + ".png")).stat().st_size > 1000
        assert (output / (name + ".pdf")).stat().st_size > 1000
    page = (output / "index.html").read_text(encoding="utf8")
    assert "OpenFreqBench" in page and "Contrastes completos" in page

    assert (output / "brand.png").is_file()
    assert 'data-name="Elegibles"' in page and 'href="pairs.csv"' in page
    assert (output / "pairs.csv").read_bytes() == (study / "pairs.csv").read_bytes()
    assert "http://" not in page and "https://" not in page
