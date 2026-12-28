"""The guide must offer an editor only where one is actually deployed."""

import json
from pathlib import Path

import pytest
from scripts.check_guide_lab import check


@pytest.mark.parametrize("studio", [False, True])
def test_landing_page_checks_assembled_site(tmp_path: Path, studio: bool) -> None:
    lab = tmp_path / "laboratory"
    lab.mkdir()
    (lab / "index.html").touch()
    path = lab / "manifest.json"
    page = lab / "studies.html"
    path.write_text(
        json.dumps({"browser_runtime": {"engine": "wasm"}} if studio else {}),
    )
    (tmp_path / "researcher").mkdir()
    (tmp_path / "researcher/index.html").touch()
    page.write_text('<a href="studies.html#studio">Method studio</a>')
    home = tmp_path / "index.html"
    for offer in (studio, not studio):
        target = "laboratory/studies.html#studio" if offer else "researcher/"
        home.write_text(f'<a href="laboratory/">Lab</a><a href="{target}">Method</a>')
        if offer == studio:
            check(tmp_path)
            broken = page if studio else tmp_path / "researcher/index.html"
            broken.unlink()
            if studio:
                page.touch()
            with pytest.raises(ValueError):
                check(tmp_path)
        else:
            with pytest.raises(ValueError, match="disagree"):
                check(tmp_path)
