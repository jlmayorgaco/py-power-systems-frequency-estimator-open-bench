"""Changelog generation is deterministic and reads only supplied commit text."""

from datetime import date

import pytest
from scripts.release_changelog import render_changelog


def test_conventional_commits_render_grouped_keepachangelog_section() -> None:
    markdown = render_changelog(
        [
            ("abcdef1234567", "fix(clock): reject invalid frame timestamp"),
            ("123456abcdef0", "feat(profile): add TTE calibration"),
            (
                "a1b2c3d4e5f67",
                "feat(api)!: change profile provenance\n\nBREAKING CHANGE: callers must set source",
            ),
        ],
        version="0.3.0.dev0",
        release_date=date(2026, 12, 15),
        previous_tag="v0.2.0.dev0",
        repository_url="https://github.com/example/project",
    )
    assert "### Breaking Changes" in markdown
    assert "### Added" in markdown
    assert "### Fixed" in markdown
    assert "callers must set source" in markdown
    assert "compare/v0.2.0.dev0...abcdef1234567" in markdown
    assert markdown.index("### Breaking Changes") < markdown.index("### Added")


def test_invalid_or_duplicate_commit_metadata_is_rejected() -> None:
    args = {
        "version": "0.3.0",
        "release_date": date(2026, 12, 15),
        "previous_tag": "v0.2.0",
        "repository_url": "https://github.com/example/project",
    }
    with pytest.raises(ValueError, match="Conventional Commit"):
        render_changelog([("abcdef1", "random commit message")], **args)
    with pytest.raises(ValueError, match="duplicate SHAs"):
        render_changelog(
            [("abcdef1", "fix: first"), ("abcdef1", "fix: second")],
            **args,
        )
