"""Tests for data-only offline prediction import."""

from __future__ import annotations

import csv
from dataclasses import asdict

import numpy as np
import pytest

from openfreqbench.application.identity import digest
from openfreqbench.application.paired import EventCase
from openfreqbench.application.protocol import EvaluationProtocol
from openfreqbench.io.prediction_csv import read_prediction_csv
from openfreqbench.io.trace_store import file_hash


@pytest.fixture
def case():
    t = np.arange(10, dtype=float) / 1000
    return EventCase("test", 17, 1000.0, 50.0, 0.002, t, np.sin(t), np.full(10, 50.0))


def _rows(case):
    return [
        [case.signal_sha256(), repr(float(t)), str(50 + i / 10), "1"]
        for i, t in enumerate(case.t_s)
    ]


def _write(path, rows, header=("signal_sha256", "t_s", "frequency_hz", "valid")):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)


def _read(path, case):
    return read_prediction_csv(
        path,
        case,
        method_id="External",
        protocol=EvaluationProtocol.event(50),
    )


def test_import_matches_grid_and_preserves_provenance(tmp_path, case):
    path = tmp_path / "pred.csv"
    rows = _rows(case)
    rows[3][2:] = ["", "0"]
    rows[4][2:] = ["49.5", "0"]
    _write(path, rows)
    result = _read(path, case)
    assert result.source_sha256 == file_hash(path)
    assert result.signal_sha256 == case.signal_sha256()
    assert result.protocol_sha256 == digest(asdict(EvaluationProtocol.event(50)))
    p = result.prediction
    assert p.method_id == "External" and p.backend == "csv-offline"
    assert p.frequency_hz.shape == (10,)
    np.testing.assert_allclose(p.frequency_hz[[0, 1, 2, 4]], [50, 50.1, 50.2, 49.5])
    assert np.isnan(p.frequency_hz[3])
    assert not p.valid[3] and not p.valid[4] and p.valid.sum() == 8
    assert [s.key for s in p.scores] == ["1cy", "100ms", "150-500ms"]
    assert not p.frequency_hz.flags.writeable and not p.valid.flags.writeable


@pytest.mark.parametrize(
    ("column", "value", "message"),
    [
        (0, "0" * 64, "SHA-256"),
        (1, "0", "time grid"),
        (1, "nan", "t_s"),
        (2, "", "frequency_hz"),
        (2, "inf", "frequency_hz"),
        (2, "=1+1", "frequency_hz"),
        (2, "__import__('os')", "frequency_hz"),
        (2, "1e999", "nonfinite"),
        (3, "true", "valid"),
        (3, "2", "valid"),
    ],
)
def test_rejects_incompatible_rows(tmp_path, case, column, value, message):
    rows = _rows(case)
    rows[1][column] = value
    path = tmp_path / "pred.csv"
    _write(path, rows)
    with pytest.raises(ValueError, match=message):
        _read(path, case)


def test_rejects_units_order_and_length(tmp_path, case):
    path = tmp_path / "pred.csv"
    rows = _rows(case)
    _write(path, rows, ("signal_sha256", "t_ms", "frequency_hz", "valid"))
    with pytest.raises(ValueError, match="header"):
        _read(path, case)
    _write(path, [*rows[:2], rows[1], *rows[3:]])
    with pytest.raises(ValueError, match="duplicate"):
        _read(path, case)
    _write(path, rows[:-1])
    with pytest.raises(ValueError, match="sample count"):
        _read(path, case)
    _write(path, [*rows, rows[-1]])
    with pytest.raises(ValueError, match="too many"):
        _read(path, case)
    _write(path, [rows[0][:-1], *rows[1:]])
    with pytest.raises(ValueError, match="four columns"):
        _read(path, case)


def test_rejects_non_numeric_invalid_samples_and_blank_method(tmp_path, case):
    path = tmp_path / "pred.csv"
    rows = _rows(case)
    rows[0][2:] = ["print('hello')", "0"]
    _write(path, rows)
    with pytest.raises(ValueError, match="frequency_hz"):
        _read(path, case)
    with pytest.raises(ValueError, match="method ID"):
        read_prediction_csv(
            path,
            case,
            method_id=" ",
            protocol=EvaluationProtocol.event(50),
        )
