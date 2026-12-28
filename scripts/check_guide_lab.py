"""Check the root landing page against the browser laboratory before upload."""

from __future__ import annotations

import argparse
from html.parser import HTMLParser
import json
from pathlib import Path


class Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.targets: set[str | None] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self.targets.add(dict(attrs).get("href"))


def _links(path: Path) -> set[str | None]:
    links = Links()
    links.feed(path.read_text(encoding="utf-8"))
    links.close()
    return links.targets


def check(site: Path) -> None:
    lab = site / "laboratory"
    home = _links(site / "index.html")
    manifest = json.loads((lab / "manifest.json").read_bytes())
    editor = bool(manifest.get("browser_runtime"))
    if "laboratory/" not in home or not (lab / "index.html").is_file():
        raise ValueError("The landing page must link to the voltage laboratory")
    if ("laboratory/studies.html#studio" in home) != editor:
        raise ValueError("Guide and laboratory disagree about the browser editor")
    if editor and "studies.html#studio" not in _links(lab / "studies.html"):
        raise ValueError("The laboratory has no Method studio navigation")
    if not editor and (
        "researcher/" not in home or not (site / "researcher/index.html").is_file()
    ):
        raise ValueError("The guide needs a working local Python route")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path)
    check(parser.parse_args().site)
