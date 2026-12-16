"""Release version helpers operate offline and only preserve the dev suffix."""

from pathlib import Path

import pytest
from scripts.release_version import (
    bump_version_file,
    bumped_version,
    check_tag,
    read_version,
)


@pytest.mark.parametrize(
    ("current", "bump", "expected"),
    [
        ("0.2.0.dev0", "major", "1.0.0.dev0"),
        ("0.2.0.dev0", "minor", "0.3.0.dev0"),
        ("0.2.0.dev0", "patch", "0.2.1.dev0"),
    ],
)
def test_bump_modes_keep_dev_suffix(current, bump, expected) -> None:
    assert bumped_version(current, bump) == expected


def test_dry_run_does_not_touch_version_file(tmp_path: Path) -> None:
    version_file = tmp_path / "_version.py"
    version_file.write_text('__version__ = "0.2.0.dev0"\n', encoding="utf8")
    before = version_file.read_bytes()
    assert bump_version_file(version_file, "patch", dry_run=True) == (
        "0.2.0.dev0",
        "0.2.1.dev0",
    )
    assert version_file.read_bytes() == before


def test_apply_changes_only_supplied_version_file(tmp_path: Path) -> None:
    version_file = tmp_path / "_version.py"
    version_file.write_text(
        '# version owner\n__version__ = "0.2.0.dev0"\n',
        encoding="utf8",
    )
    before = set(tmp_path.iterdir())
    bump_version_file(version_file, "minor", dry_run=False)
    after = set(tmp_path.iterdir())
    assert before == after
    assert read_version(version_file)[0] == "0.3.0.dev0"


def test_tag_guard_compares_only_supplied_value_to_package_version() -> None:
    assert check_tag("v0.2.0.dev0", "0.2.0.dev0")
    assert not check_tag("v0.2.0", "0.2.0.dev0")


def test_rejects_non_dev_versions() -> None:
    with pytest.raises(ValueError, match=r"preserves \.dev0"):
        bumped_version("0.2.0", "patch")


def test_stable_tag_can_be_checked_after_an_authorized_version_promotion(tmp_path):
    path = tmp_path / "_version.py"
    path.write_text('__version__ = "0.2.0"\n', encoding="utf8")
    assert check_tag("v0.2.0", read_version(path)[0])
    with pytest.raises(ValueError):
        bump_version_file(path, "patch", dry_run=False)
    assert read_version(path)[0] == "0.2.0"
