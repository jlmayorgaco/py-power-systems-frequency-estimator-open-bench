"""Release note sections render from changelog without remote metadata access."""

import pytest
from scripts.release_notes import render_release_notes


def test_release_notes_include_highlights_breaking_and_deduplicated_contributors() -> (
    None
):
    changelog = """## [0.3.0.dev0] - 2026-12-15

### Breaking Changes
- Update API ([abcdef1](https://github.com/example/project/commit/abcdef1))

### Added
- Add calibration ([123456a](https://github.com/example/project/commit/123456a))

### Fixed
- Correct timing
"""
    notes = render_release_notes(
        changelog,
        version="0.3.0.dev0",
        contributors=["alice", "@bob", "alice"],
    )
    assert "### Highlights" in notes and "Add calibration" in notes
    assert "### Breaking Changes" in notes and "Update API" in notes
    assert notes.count("@alice") == 1 and "@bob" in notes
    assert "### Full Changelog" in notes


def test_release_notes_reject_invalid_contributor_markup() -> None:
    with pytest.raises(ValueError, match="GitHub handles"):
        render_release_notes("", version="0.3.0", contributors=["alice\n## injection"])
