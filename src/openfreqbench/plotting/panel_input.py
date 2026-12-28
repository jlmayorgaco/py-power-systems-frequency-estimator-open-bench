"""Select one F34/F35 estimator trace from a panel report CSV."""

from __future__ import annotations

import csv
from decimal import Decimal, InvalidOperation
import io
import math

_BASE_FIELDS = ("case", "block", "time_ms", "voltage_pu", "reference_hz")
_OUTPUT_FIELDS = ("time_s", "voltage_pu", "reference_hz", "estimate_hz")
_RESERVED = frozenset((*_BASE_FIELDS, *_OUTPUT_FIELDS, "error_mhz"))
_EXPECTED_COUNT = 5201


def select_panel_trace(text: str, case: str, method: str) -> str:
    """Return a standard event-bundle CSV for one panel case and estimator."""
    if case not in {"F34", "F35"}:
        raise ValueError("case must be F34 or F35")
    if not isinstance(method, str) or not method or method in _RESERVED:
        raise ValueError("method must name a non-reserved estimator column")
    try:
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        header = next(reader)
    except (csv.Error, StopIteration) as exc:
        raise ValueError("trace CSV is empty or malformed") from exc
    if len(set(header)) != len(header):
        raise ValueError("trace CSV contains duplicate fields")
    if (
        len(header) <= len(_BASE_FIELDS)
        or tuple(header[: len(_BASE_FIELDS)]) != _BASE_FIELDS
    ):
        raise ValueError("trace CSV has invalid base fields")
    methods = header[len(_BASE_FIELDS) :]
    if method not in methods:
        raise ValueError(f"estimator column not found: {method}")
    if any(
        not name.strip() or len(name) > 32 or not name.isprintable() or "$" in name
        for name in methods
    ):
        raise ValueError("trace CSV contains an invalid estimator field")
    if any(name in _RESERVED for name in methods):
        raise ValueError("trace CSV contains a reserved estimator field")
    selected: list[list[str]] = []
    seen_times: dict[str, set[Decimal]] = {"F34": set(), "F35": set()}
    row_count = 0
    try:
        for line, values in enumerate(reader, start=2):
            if len(values) != len(header):
                raise ValueError(f"trace row {line} has the wrong number of fields")
            row_count += 1
            row = dict(zip(header, values, strict=True))
            if row["case"] not in {"F34", "F35"}:
                raise ValueError(f"unrelated case on trace row {line}")
            if row["block"] != "0":
                raise ValueError(f"trace row {line} is not block 0")
            try:
                tm = Decimal(row["time_ms"])
            except InvalidOperation as exc:
                raise ValueError(f"invalid time_ms on trace row {line}") from exc
            if not tm.is_finite():
                raise ValueError(f"non-finite time_ms on trace row {line}")
            case_times = seen_times[row["case"]]
            if tm in case_times:
                raise ValueError(f"duplicate {row['case']} time on trace row {line}")
            expected = Decimal(-20) + Decimal(len(case_times)) / 10
            if tm != expected:
                raise ValueError(f"unexpected time grid on trace row {line}")
            case_times.add(tm)
            if row["case"] == case:
                selected.append(values)
            for field in (*_BASE_FIELDS[3:], *methods):
                value = row[field].strip()
                if not value:
                    if field in _BASE_FIELDS[3:]:
                        raise ValueError(f"blank {field} on trace row {line}")
                    continue
                try:
                    number = float(value)
                except ValueError as exc:
                    raise ValueError(f"invalid {field} on trace row {line}") from exc
                if not math.isfinite(number):
                    raise ValueError(f"non-finite {field} on trace row {line}")
    except csv.Error as exc:
        raise ValueError("malformed trace CSV") from exc
    if row_count != 2 * _EXPECTED_COUNT:
        raise ValueError("trace CSV must contain exactly F34 and F35 block 0 grids")
    if len(selected) != _EXPECTED_COUNT:
        raise ValueError(f"selected {case} block 0 trace is incomplete")
    if any(len(times) != _EXPECTED_COUNT for times in seen_times.values()):
        raise ValueError("trace CSV has an incomplete F34 or F35 grid")
    estimator_index = header.index(method)
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(_OUTPUT_FIELDS)
    for values in selected:
        row = dict(zip(header, values, strict=True))
        time_s = format(Decimal(row["time_ms"]) / Decimal(1000), "f")
        writer.writerow(
            (time_s, row["voltage_pu"], row["reference_hz"], values[estimator_index]),
        )
    return output.getvalue()
