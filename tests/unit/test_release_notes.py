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


def test_curated_release_selects_one_version_and_preserves_commit_links() -> None:
    curated = """# Changelog

## [0.2.0] - 2026-12-16
### Highlights
- Add paired studies ([abc123](https://github.com/example/project/commit/abc123))
### Breaking Changes
- Remove obsolete API ([def456](https://github.com/example/project/commit/def456))
### Contributors
- @unverified
## [0.1.0] - 2026-01-01
### Highlights
- Old feature
"""
    generated = "## What's Changed\n* Fix timing by @alice in https://github.com/example/pull/1\n"
    notes = render_release_notes(
        generated,
        version="0.2.0",
        curated_changelog=curated,
        contributors=["Alice", "@alice", "bob"],
    )
    assert "Add paired studies" in notes and "/commit/abc123" in notes
    assert "Remove obsolete API" in notes and "/commit/def456" in notes
    assert "Fix timing" in notes and "### Full Changelog" in notes
    assert "Old feature" not in notes and "@unverified" not in notes
    assert notes.count("@Alice") == 1 and "@bob" in notes


def test_missing_curated_version_uses_generated_changelog_without_old_releases() -> (
    None
):
    auto = "## [0.2.0]\n### Added\n- Current\n## [0.1.0]\n### Added\n- Old\n"
    notes = render_release_notes(
        auto,
        version="0.2.0",
        curated_changelog="## [0.1.0]\n- Old",
    )
    assert "Current" in notes and "Old" not in notes


def test_curated_highlights_preserve_generated_breaking_changes() -> None:
    notes = render_release_notes(
        "## [0.2.0]\n### Breaking Changes\n- Change units\n- Drop old format\n",
        version="0.2.0",
        curated_changelog="## [0.2.0]\n### Added\n- Feature\n### Breaking Changes\n- Change units\n",
    )
    summary = notes.partition("### Full Changelog")[0]
    assert "Feature" in summary and "Drop old format" in summary
    assert summary.count("Change units") == 1


def test_duplicate_curated_versions_are_rejected() -> None:
    with pytest.raises(ValueError, match="duplicate changelog sections"):
        render_release_notes(
            "",
            version="0.2.0",
            curated_changelog="## [0.2.0]\n## 0.2.0\n",
        )
