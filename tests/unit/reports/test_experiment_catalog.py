"""Only reviewed metadata can become visible in the static catalog."""

from datetime import date

import pytest

from openfreqbench.reports.experiment_catalog import CatalogEntry, render_catalog


def test_approval_scope_and_safe_links(tmp_path):
    private = CatalogEntry("a" * 64, "Private title", 1)
    reviewed = CatalogEntry(
        "b" * 64,
        "<script>run()</script>",
        8,
        "internal-reviewer",
        date(2026, 1, 1),
    )
    index = render_catalog([private, reviewed], tmp_path / "site")
    html = index.read_text(encoding="utf8")
    assert "Private title" not in html and "internal-reviewer" not in html
    assert "<script>" not in html and "&lt;script&gt;" in html
    page = reviewed.plan_sha256 + ".html"
    assert page in html and (index.parent / page).is_file()
    assert "internal-reviewer" not in (index.parent / page).read_text(encoding="utf8")
    assert not (index.parent / (private.plan_sha256 + ".html")).exists()
    with pytest.raises(ValueError):
        CatalogEntry("../../file", "x", 1)
    with pytest.raises(ValueError):
        CatalogEntry("a" * 64, "x", 1, "reviewer")
