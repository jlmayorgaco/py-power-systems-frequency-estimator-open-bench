"""Static, manually approved entries with a minimal public metadata surface."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from html import escape
from pathlib import Path
import re

from openfreqbench.io.trace_store import new_directory


@dataclass(frozen=True)
class CatalogEntry:
    plan_sha256: str
    title: str
    trial_count: int
    approved_by: str | None = None
    approved_on: date | None = None

    def __post_init__(self) -> None:
        if not re.fullmatch("[0-9a-f]{64}", self.plan_sha256) or not self.title.strip():
            raise ValueError("Invalid entry identity")
        if type(self.trial_count) is not int or self.trial_count <= 0:
            raise ValueError("Invalid trial count")
        if self.approved_on is not None and not isinstance(self.approved_on, date):
            raise ValueError("Approval date required")
        if (self.approved_on is None) != (
            not self.approved_by or not self.approved_by.strip()
        ):
            raise ValueError("Approval requires both reviewer and date")


def render_catalog(entries: list[CatalogEntry], target: Path) -> Path:
    """Build an isolated static catalog. The reviewer's identity stays private."""
    with new_directory(target) as stage:
        links = []
        for item in entries:
            if item.approved_on is None:
                continue
            name = item.plan_sha256 + ".html"
            title = escape(item.title)
            with (stage / name).open("x", encoding="utf8") as page:
                page.write(
                    f'<!doctype html><meta charset="utf-8"><title>{title}</title><h1>{title}</h1>'
                    f"<p>{item.trial_count} trials</p><code>{item.plan_sha256}</code>"
                    f'<p>Reviewed {item.approved_on.isoformat()}</p><a href="index.html">All studies</a>',
                )
            if not (stage / name).is_file():
                raise ValueError("Missing catalog page")
            links.append(f'<li><a href="{name}">{title}</a></li>')
        (stage / "index.html").write_text(
            '<!doctype html><meta charset="utf-8"><title>OpenFreqBench</title>'
            "<h1>Reviewed studies</h1><ul>" + "".join(links) + "</ul>",
            encoding="utf8",
        )
    return target / "index.html"
