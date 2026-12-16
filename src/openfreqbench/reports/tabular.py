"""Deterministic, provenance-carrying tables exported from a verified trace store."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from openfreqbench.application.ports import TraceStore
from openfreqbench.io.trace_store import DirectoryTraceStore, new_directory


@dataclass(frozen=True)
class TabularExportPaths:
    """Paths published by :func:`export_tables`."""

    output_dir: Path
    frames_parquet: Path | None = None
    summary_parquet: Path | None = None
    workbook_xlsx: Path | None = None
    summary_csv: Path | None = None
    methods_markdown: Path | None = None


def _frame_schema(pa: Any, metadata: dict[str, Any]) -> Any:
    fields = [
        pa.field("t", pa.float64(), nullable=False),
        pa.field("f_est", pa.float64(), nullable=True),
        pa.field("f_true", pa.float64(), nullable=True),
        pa.field("rocof_est", pa.float64(), nullable=True),
        pa.field("rocof_true", pa.float64(), nullable=True),
        pa.field("estimator_id", pa.string(), nullable=False),
        pa.field("scenario_id", pa.string(), nullable=False),
        pa.field("seed", pa.int64(), nullable=False),
        pa.field("sample_index", pa.int64(), nullable=False),
        pa.field("valid", pa.bool_(), nullable=False),
        pa.field("signal_sha256", pa.string(), nullable=False),
    ]
    key_values = {
        b"schema_version": b"ofb-frames-v1",
        b"plan_sha256": str(metadata["plan_sha256"]).encode("ascii"),
        b"experiment_id": str(metadata["plan"]["experiment_id"]).encode("utf-8"),
        b"scenario_id": str(metadata["plan"]["scenario"]["id"]).encode("utf-8"),
        b"units": json.dumps(
            {
                "t": "s",
                "f_est": "Hz",
                "f_true": "Hz",
                "rocof_est": "Hz/s",
                "rocof_true": "Hz/s",
            },
            sort_keys=True,
            allow_nan=False,
        ).encode("utf-8"),
        b"source_units": json.dumps(
            metadata["units"],
            sort_keys=True,
            allow_nan=False,
        ).encode("utf-8"),
        b"provenance": json.dumps(
            metadata["provenance"],
            sort_keys=True,
            allow_nan=False,
        ).encode("utf-8"),
        b"rocof_note": b"RoCoF is null because it is not stored in the verified source traces; no derivative was inferred.",
    }
    return pa.schema(fields, metadata=key_values)


def _write_frames_parquet(
    store: TraceStore | DirectoryTraceStore,
    destination: Path,
    metadata: dict[str, Any],
) -> None:
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise RuntimeError(
            "Parquet export requires the optional 'pyarrow' dependency",
        ) from exc

    schema = _frame_schema(pa, metadata)
    path = destination / "frames.parquet"
    writer = pq.ParquetWriter(path, schema, compression="zstd", version="2.6")
    try:
        for trial in store.read():
            case = trial.case
            reference = case.reference_hz
            for prediction in trial.predictions:
                size = case.t_s.size
                columns = {
                    "t": case.t_s,
                    "f_est": prediction.frequency_hz,
                    "f_true": [None] * size if reference is None else reference,
                    "rocof_est": [None] * size,
                    "rocof_true": [None] * size,
                    "estimator_id": [prediction.method_id] * size,
                    "scenario_id": [case.scenario_id] * size,
                    "seed": [case.seed] * size,
                    "sample_index": list(range(size)),
                    "valid": prediction.valid,
                    "signal_sha256": [trial.signal_sha256] * size,
                }
                table = pa.Table.from_pydict(columns, schema=schema)
                writer.write_table(table, row_group_size=min(size, 65_536))
    finally:
        writer.close()


def _summary_schema(pa: Any, metadata: dict[str, Any], export_time: str) -> Any:
    fields = [
        pa.field("experiment_id", pa.string(), nullable=False),
        pa.field("scenario_id", pa.string(), nullable=False),
        pa.field("estimator_id", pa.string(), nullable=False),
        pa.field("backend", pa.string(), nullable=False),
        pa.field("seed", pa.int64(), nullable=False),
        pa.field("signal_sha256", pa.string(), nullable=False),
        pa.field("window", pa.string(), nullable=False),
        pa.field("status", pa.string(), nullable=False),
        pa.field("expected", pa.int64(), nullable=False),
        pa.field("observed", pa.int64(), nullable=False),
        pa.field("valid", pa.int64(), nullable=False),
        pa.field("coverage_fraction", pa.float64(), nullable=True),
        pa.field("rmse_hz", pa.float64(), nullable=True),
        pa.field("peak_hz", pa.float64(), nullable=True),
        pa.field("fe_hz", pa.float64(), nullable=True),
        pa.field("rfe_hz_per_s", pa.float64(), nullable=True),
        pa.field("tve", pa.float64(), nullable=True),
        pa.field("latency_s", pa.float64(), nullable=True),
        pa.field("fairness_pass", pa.bool_(), nullable=True),
    ]
    units = {
        "coverage_fraction": "1",
        "rmse_hz": "Hz",
        "peak_hz": "Hz",
        "fe_hz": "Hz",
        "rfe_hz_per_s": "Hz/s",
        "tve": "1",
        "latency_s": "s",
    }
    extra = {
        b"schema_version": b"ofb-summary-v1",
        b"export_time": export_time.encode("ascii"),
        b"suite_sha": str(metadata["plan_sha256"]).encode("ascii"),
        b"units": json.dumps(units, sort_keys=True, allow_nan=False).encode("utf-8"),
        b"provenance": json.dumps(
            metadata["provenance"],
            sort_keys=True,
            allow_nan=False,
        ).encode("utf-8"),
        b"unavailable_metrics": b"FE, RFE, TVE, latency, and fairness are null when not present in the verified TraceStore; no values are inferred.",
    }
    return pa.schema(fields, metadata=extra)


def _summary_records(
    store: TraceStore | DirectoryTraceStore,
    metadata: dict[str, Any],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    plan = metadata["plan"]
    for trial in store.read():
        for prediction in trial.predictions:
            for score in prediction.scores:
                coverage = score.valid / score.expected if score.expected > 0 else None
                rows.append(
                    {
                        "experiment_id": plan["experiment_id"],
                        "scenario_id": trial.case.scenario_id,
                        "estimator_id": prediction.method_id,
                        "backend": prediction.backend,
                        "seed": trial.case.seed,
                        "signal_sha256": trial.signal_sha256,
                        "window": score.key,
                        "status": score.status,
                        "expected": score.expected,
                        "observed": score.observed,
                        "valid": score.valid,
                        "coverage_fraction": coverage,
                        "rmse_hz": score.rmse_hz,
                        "peak_hz": score.peak_hz,
                        "fe_hz": None,
                        "rfe_hz_per_s": None,
                        "tve": None,
                        "latency_s": None,
                        "fairness_pass": None,
                    },
                )
    return rows


def _write_summary_parquet(
    store: TraceStore | DirectoryTraceStore,
    destination: Path,
    metadata: dict[str, Any],
    export_time: str,
) -> None:
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise RuntimeError(
            "Parquet export requires the optional 'pyarrow' dependency",
        ) from exc

    schema = _summary_schema(pa, metadata, export_time)
    rows = _summary_records(store, metadata)
    table = pa.Table.from_pylist(rows, schema=schema)
    pq.write_table(
        table,
        destination / "summary.parquet",
        compression="zstd",
        version="2.6",
    )


def _write_summary_csv(
    store: TraceStore | DirectoryTraceStore,
    destination: Path,
    metadata: dict[str, Any],
    export_time: str,
    round_digits: int | None,
) -> None:
    fields = (
        "experiment_id",
        "scenario_id",
        "estimator_id",
        "backend",
        "seed",
        "signal_sha256",
        "window",
        "status",
        "expected",
        "observed",
        "valid",
        "coverage_fraction",
        "rmse_hz",
        "peak_hz",
        "suite_sha",
        "export_time_utc",
    )
    rows = sorted(
        _summary_records(store, metadata),
        key=lambda row: (row["seed"], row["estimator_id"], row["window"]),
    )
    path = destination / "summary.csv"
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=fields,
            delimiter=",",
            lineterminator="\n",
        )
        writer.writeheader()
        for row in rows:
            values: dict[str, Any] = {
                field: row[field] for field in fields if field in row
            }
            values["suite_sha"] = metadata["plan_sha256"]
            values["export_time_utc"] = export_time
            for metric in ("coverage_fraction", "rmse_hz", "peak_hz"):
                number = values.get(metric)
                if number is None:
                    values[metric] = ""
                elif not math.isfinite(float(number)):
                    raise ValueError(f"Nonfinite {metric} in verified summary")
                elif round_digits is not None:
                    values[metric] = round(float(number), round_digits)
                else:
                    values[metric] = format(float(number), ".17g")
            writer.writerow(values)


def _write_workbook(
    store: TraceStore | DirectoryTraceStore,
    destination: Path,
    metadata: dict[str, Any],
) -> None:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError as exc:
        raise RuntimeError(
            "XLSX export requires the optional 'openpyxl' dependency",
        ) from exc

    workbook = Workbook()
    summary = workbook.active
    summary.title = "summary"
    summary_rows = _summary_records(store, metadata)
    summary_fields = (
        [*summary_rows[0].keys(), "suite_sha"]
        if summary_rows
        else [
            "experiment_id",
            "scenario_id",
            "estimator_id",
            "backend",
            "seed",
            "signal_sha256",
            "window",
            "status",
            "expected",
            "observed",
            "valid",
            "coverage_fraction",
            "rmse_hz",
            "peak_hz",
            "fe_hz",
            "rfe_hz_per_s",
            "tve",
            "latency_s",
            "fairness_pass",
            "suite_sha",
        ]
    )
    summary.append(summary_fields)
    suite_sha = str(metadata["plan_sha256"])
    for row in sorted(
        summary_rows,
        key=lambda item: (item["seed"], item["estimator_id"], item["window"]),
    ):
        summary.append([row[field] for field in summary_fields[:-1]] + [suite_sha])

    methods = workbook.create_sheet("methods")
    method_fields = ("estimator_id", "variant", "parameters")
    methods.append(method_fields)
    for method in sorted(metadata["plan"]["methods"], key=lambda item: item["id"]):
        methods.append(
            (
                method["id"],
                method["variant"],
                json.dumps(
                    method["parameters"],
                    sort_keys=True,
                    ensure_ascii=False,
                    allow_nan=False,
                ),
            ),
        )

    header_fill = PatternFill("solid", fgColor="17324D")
    header_font = Font(color="FFFFFF", bold=True)
    band_fill = PatternFill("solid", fgColor="F1F5F8")
    for sheet in (summary, methods):
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="left", vertical="center")
        for row_index in range(2, sheet.max_row + 1):
            for cell in sheet[row_index]:
                if cell.data_type == "f":
                    cell.data_type = "s"
                if row_index % 2 == 0:
                    cell.fill = band_fill
                if isinstance(cell.value, int | float) and not isinstance(
                    cell.value,
                    bool,
                ):
                    cell.alignment = Alignment(horizontal="right")
        for column in sheet.columns:
            letter = get_column_letter(column[0].column)
            width = max(len(str(cell.value or "")) for cell in column)
            sheet.column_dimensions[letter].width = min(max(width + 2, 10), 42)

    for column_name in ("coverage_fraction", "tve"):
        column_index = summary_fields.index(column_name) + 1
        for cells in summary.iter_cols(
            min_col=column_index,
            max_col=column_index,
            min_row=2,
        ):
            for cell in cells:
                cell.number_format = "0.00%"
    for column_name in ("rmse_hz", "peak_hz", "fe_hz", "rfe_hz_per_s", "latency_s"):
        column_index = summary_fields.index(column_name) + 1
        for cells in summary.iter_cols(
            min_col=column_index,
            max_col=column_index,
            min_row=2,
        ):
            for cell in cells:
                cell.number_format = "0.000000"
    numeric_headers = {
        "seed",
        "expected",
        "observed",
        "valid",
        "coverage_fraction",
        "rmse_hz",
        "peak_hz",
        "fe_hz",
        "rfe_hz_per_s",
        "tve",
        "latency_s",
    }
    for header in summary[1]:
        if header.value in numeric_headers:
            for row_index in range(2, summary.max_row + 1):
                summary.cell(row_index, header.column).alignment = Alignment(
                    horizontal="right",
                )
    workbook.properties.creator = "OpenFreqBench"
    workbook.properties.title = "OpenFreqBench tabular report"
    workbook.properties.created = datetime(2000, 1, 1, tzinfo=timezone.utc)
    workbook.properties.modified = datetime(2000, 1, 1, tzinfo=timezone.utc)
    # openpyxl resets dcterms:modified at save time and uses the current
    # clock in the ZIP headers. Normalize both for stable archive hashes.
    temporary = destination / ".workbook.xlsx"
    workbook.save(temporary)
    with (
        ZipFile(temporary) as source,
        ZipFile(destination / "report.xlsx", "w") as target,
    ):
        for name in sorted(source.namelist()):
            content = source.read(name)
            if name == "docProps/core.xml":
                content = re.sub(
                    rb"(<dcterms:modified[^>]*>)[^<]*",
                    rb"\g<1>2000-01-01T00:00:00Z",
                    content,
                )
            info = ZipInfo(name, date_time=(2000, 1, 1, 0, 0, 0))
            info.create_system = 3
            target.writestr(info, content, compress_type=ZIP_DEFLATED)
    temporary.unlink()


def _markdown_fence(value: str) -> str:
    longest = max(
        (len(match.group(0)) for match in re.finditer(r"`+", value)),
        default=0,
    )
    return "`" * max(3, longest + 1)


def methods_appendix_markdown(metadata: dict[str, Any]) -> str:
    """Render deterministic method/configuration documentation from store metadata."""
    plan = metadata["plan"]
    parameters = dict(plan["scenario"]["parameters"])
    fs_hz = parameters.get("fs_hz")
    windows = plan["protocol"].get("windows", [])
    provenance = metadata.get("provenance", {})
    machine_card = provenance.get("machine_card")
    latencies = provenance.get("latency_samples_by_method", {})
    lines = [
        "# Methods appendix",
        "",
        f"- Experiment: `{plan['experiment_id']}`",
        f"- Scenario: `{plan['scenario']['id']}`",
        f"- Plan SHA-256: `{metadata['plan_sha256']}`",
        f"- Sampling frequency: {fs_hz if fs_hz is not None else 'not recorded'} Hz",
        "- Source: verified `DirectoryTraceStore` plan and manifest; no executable run file was loaded.",
        "",
        "## Evaluation windows",
        "",
        "| Window | Start [s] | Stop [s] | Mode |",
        "|---|---:|---:|---|",
    ]
    mode = plan["protocol"].get("mode", "not recorded")
    for window in windows:
        lines.append(
            f"| {window['key']} | {window['start_s']} | {window['stop_s']} | {mode} |",
        )
    lines.extend(("", "## Estimators", ""))
    for method in sorted(plan["methods"], key=lambda item: item["id"]):
        method_id = str(method["id"])
        lines.extend(
            (
                f"### {method_id}",
                "",
                f"- Variant: {method['variant']}",
                f"- Structural latency: {latencies.get(method_id, 'not recorded in the store')} samples",
                "- Configuration:",
                "",
            ),
        )
        config = json.dumps(
            method["parameters"],
            sort_keys=True,
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
        )
        fence = _markdown_fence(config)
        lines.extend((fence + "json", config, fence, ""))
    lines.extend(("## Machine card", ""))
    if machine_card is None:
        lines.extend(
            ("Machine card: not recorded in the verified store provenance.", ""),
        )
    else:
        card = json.dumps(
            machine_card,
            sort_keys=True,
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
        )
        fence = _markdown_fence(card)
        lines.extend((fence + "json", card, fence, ""))
    return "\n".join(lines)


def write_methods_appendix(
    store: TraceStore | DirectoryTraceStore,
    output: Path,
) -> Path:
    """Write a deterministic methods appendix from verified plan/provenance metadata."""
    metadata = store.metadata()
    store.verify()
    destination = Path(output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(methods_appendix_markdown(metadata))
    return destination


def _appendix_source(
    metadata: dict[str, Any],
    run_file: Path | None,
    summary: Path | None,
) -> dict[str, Any]:
    """Bind an optional observed machine card to the exact saved plan and code."""
    if summary is not None:
        import pyarrow.parquet as pq

        # A dataset scan can keep an asynchronous file handle alive after
        # read_table returns. Windows then rejects the staging directory rename.
        with summary.open("rb") as stream:
            score_table = pq.ParquetFile(stream).read(
                columns=["estimator_id", "window", "seed"],
                use_threads=False,
            )
        header = score_table.schema.metadata or {}
        expected = {
            (m["id"], w["key"], seed)
            for seed in metadata["plan"]["seeds"]
            for m in metadata["plan"]["methods"]
            for w in metadata["plan"]["protocol"]["windows"]
        }
        actual = {
            (r["estimator_id"], r["window"], r["seed"]) for r in score_table.to_pylist()
        }
        if (
            header.get(b"suite_sha") != metadata["plan_sha256"].encode("ascii")
            or expected != actual
            or len(expected) != len(score_table)
        ):
            raise ValueError(
                "Summary and methods appendix have different plans or score identities",
            )
    if run_file is None:
        return metadata
    run = json.loads(run_file.read_text(encoding="utf-8"))
    if (
        not isinstance(run, dict)
        or run.get("schema") != "ofb-run-v1"
        or run.get("suite_sha256") != metadata["plan_sha256"]
        or run.get("code_sha256") != metadata["provenance"]["code_sha256"]
        or run.get("realization_seeds") != metadata["plan"]["seeds"]
        or not isinstance(run.get("machine"), dict)
    ):
        raise ValueError(
            "Profiling manifest does not match the study plan, code and seeds",
        )
    machine = {
        key: run["machine"][key]
        for key in ("cpu", "os", "numpy", "python", "ram_bytes")
        if key in run["machine"]
    }
    return {
        **metadata,
        "provenance": {**metadata["provenance"], "machine_card": machine},
    }


def export_tables(
    store: TraceStore | DirectoryTraceStore,
    output: Path,
    *,
    parquet: bool = False,
    xlsx: bool = False,
    round_digits: int | None = None,
    run_file: Path | None = None,
) -> TabularExportPaths:
    """Export deterministic score and sample tables from a verified trace store.

    CSV summary output is always available without extra dependencies. Parquet
    and XLSX engines are imported only when their corresponding output is requested.
    """
    if type(parquet) is not bool or type(xlsx) is not bool:
        raise ValueError("parquet and xlsx flags must be booleans")
    if round_digits is not None and (
        type(round_digits) is not int or not 0 <= round_digits <= 15
    ):
        raise ValueError("round_digits must be an integer from 0 to 15 or None")
    metadata = store.metadata()
    verified = store.verify()
    if verified != len(metadata["cases"]):
        raise ValueError("TraceStore verification count does not match its manifest")
    destination = Path(output)
    export_time = (
        datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    )
    with new_directory(destination) as pending:
        _write_summary_csv(store, pending, metadata, export_time, round_digits)
        if parquet:
            _write_frames_parquet(store, pending, metadata)
            _write_summary_parquet(store, pending, metadata, export_time)
        if xlsx:
            _write_workbook(store, pending, metadata)
        appendix = _appendix_source(
            metadata,
            run_file,
            pending / "summary.parquet" if parquet else None,
        )
        (pending / "methods.md").write_text(
            methods_appendix_markdown(appendix),
            encoding="utf-8",
            newline="\n",
        )
    return TabularExportPaths(
        destination,
        frames_parquet=destination / "frames.parquet" if parquet else None,
        summary_parquet=destination / "summary.parquet" if parquet else None,
        workbook_xlsx=destination / "report.xlsx" if xlsx else None,
        summary_csv=destination / "summary.csv",
        methods_markdown=destination / "methods.md",
    )
