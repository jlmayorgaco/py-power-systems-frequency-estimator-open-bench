"""Complexity report section contains reproducible table and plot artifacts."""

from io import BytesIO

from matplotlib.backends.backend_pdf import PdfPages
import pytest

from openfreqbench.reports.complexity_report import (
    append_complexity_section,
    build_complexity_section,
    export_complexity_pdf,
)


def test_build_and_append_measured_complexity_section(tmp_path) -> None:
    section = build_complexity_section(
        {"method-b": ([10, 20, 40, 80], [15_000, 25_000, 45_000, 85_000])},
        source="measured",
    )
    assert list(section.fits) == ["method-b"]
    assert section.classifications["method-b"].complexity_class == "O(N)"
    path = tmp_path / "complexity.pdf"
    export_complexity_pdf(section, path)
    assert path.read_bytes().startswith(b"%PDF")
    with pytest.raises(FileExistsError):
        export_complexity_pdf(section, path)

    buffer = BytesIO()
    with PdfPages(buffer) as pdf:
        append_complexity_section(pdf, section)
    assert buffer.getvalue().startswith(b"%PDF")


def test_synthetic_report_has_explicit_provenance() -> None:
    section = build_complexity_section(
        {"method": ([10, 20, 30], [10_000, 20_000, 30_000])},
        source="synthetic",
    )
    assert section.fits["method"].source == "synthetic"
    assert section.classifications["method"].source == "synthetic"


def test_reproducible_stamped_measurement_pdf(tmp_path):
    from datetime import datetime, timezone

    from openfreqbench.reports.complexity_report import (
        build_complexity_section,
        export_complexity_pdf,
    )

    paths = [tmp_path / "one.pdf", tmp_path / "two.pdf"]
    for path in paths:
        section = build_complexity_section(
            {"control": ([10, 20, 30, 40, 50, 60], [25, 45, 65, 85, 105, 125])},
            source="synthetic",
        )
        export_complexity_pdf(
            section,
            path,
            git_sha="a" * 40,
            build_time=datetime(2026, 12, 15, tzinfo=timezone.utc),
        )
    content = paths[0].read_bytes()
    assert content == paths[1].read_bytes()
    assert b"git_sha=" + b"a" * 40 in content and b"build_time=2026-12-15" in content
