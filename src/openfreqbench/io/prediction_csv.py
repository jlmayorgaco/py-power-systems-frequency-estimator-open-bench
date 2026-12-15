"""Import offline frequency predictions on the exact input signal grid."""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass
import math
from pathlib import Path
import re

import numpy as np

from openfreqbench.application.identity import digest
from openfreqbench.application.paired import EventCase, Prediction, score_prediction
from openfreqbench.application.protocol import EvaluationProtocol
from openfreqbench.io.trace_store import file_hash

_COLUMNS = ["signal_sha256", "t_s", "frequency_hz", "valid"]
_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


@dataclass(frozen=True)
class ImportedPrediction:
    """Scored values and identities of their source, input signal and protocol."""

    prediction: Prediction
    source_sha256: str
    signal_sha256: str
    protocol_sha256: str


def _finite_number(value: str, *, column: str, line: int) -> float:
    if not _NUMBER.fullmatch(value):
        raise ValueError(f"Line {line}: invalid {column}")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"Line {line}: nonfinite {column}")
    return result


def read_prediction_csv(
    path: Path,
    case: EventCase,
    *,
    method_id: str,
    protocol: EvaluationProtocol,
) -> ImportedPrediction:
    """Read one seed's predictions without interpreting any field as executable code.

    The header and every timestamp must match the declared units and input grid.
    Empty frequencies are allowed only for invalid samples and are stored as NaN.
    """
    if not isinstance(method_id, str) or not method_id.strip():
        raise ValueError("Expected a nonempty method ID")
    signal_hash = case.signal_sha256()
    source_hash = file_hash(path)
    frequencies: list[float] = []
    validity: list[bool] = []
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        try:
            if next(reader, None) != _COLUMNS:
                raise ValueError(
                    "Expected CSV header signal_sha256,t_s,frequency_hz,valid",
                )
            for index, row in enumerate(reader):
                line = reader.line_num
                if len(row) != len(_COLUMNS):
                    raise ValueError(f"Line {line}: expected four columns")
                if index >= case.t_s.size:
                    raise ValueError(f"Line {line}: too many samples")
                signal, time, frequency, valid = row
                if signal != signal_hash:
                    raise ValueError(f"Line {line}: signal SHA-256 mismatch")
                timestamp = _finite_number(time, column="t_s", line=line)
                if timestamp != float(case.t_s[index]):
                    raise ValueError(
                        f"Line {line}: time grid mismatch or duplicate timestamp",
                    )
                if valid not in ("0", "1"):
                    raise ValueError(f"Line {line}: valid must be 0 or 1")
                if not frequency and valid == "0":
                    value = float("nan")
                else:
                    value = _finite_number(frequency, column="frequency_hz", line=line)
                frequencies.append(value)
                validity.append(valid == "1")
        except csv.Error as exc:
            raise ValueError(f"Malformed CSV at line {reader.line_num}") from exc
    if len(frequencies) != case.t_s.size:
        raise ValueError("CSV sample count does not match input grid")
    if file_hash(path) != source_hash:
        raise ValueError("CSV changed during import")
    prediction = score_prediction(
        case,
        method_id,
        "csv-offline",
        np.array(frequencies, dtype=np.float64),
        np.array(validity, dtype=np.bool_),
        spans=protocol.resolve(case),
    )
    return ImportedPrediction(
        prediction,
        source_hash,
        signal_hash,
        digest(asdict(protocol)),
    )
