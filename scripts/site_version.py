"""Stamp a built MkDocs site with a validated release identifier."""

from __future__ import annotations

import argparse
import ast
import html
import os
from pathlib import Path
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]
VERSION_FILE = ROOT / "src/openfreqbench/_version.py"
VERSION = re.compile(
    r"[0-9]+\.[0-9]+\.[0-9]+(?:(?:a|b|rc)[0-9]+|\.post[0-9]+|\.dev[0-9]+)?",
)
SHA = re.compile(r"[0-9a-fA-F]{40}")
ASSET = re.compile(
    r"""(?<![\w:-])(?P<attr>href|src)=(?P<quote>["'])(?P<url>.*?)(?P=quote)""",
    re.I,
)
BADGE = re.compile(
    r"<!-- ofb-site-version:start -->.*?<!-- ofb-site-version:end -->",
    re.S,
)


def package_version(path: Path = VERSION_FILE) -> str:
    """Read the literal version without importing the package."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    values = [
        ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "__version__"
            for target in node.targets
        )
    ]
    if (
        len(values) != 1
        or not isinstance(values[0], str)
        or not VERSION.fullmatch(values[0])
    ):
        raise ValueError("Expected one safe __version__ literal")
    return values[0]


def resolve_version(ref_type: str, ref_name: str, sha: str, version: str) -> str:
    """Resolve a main build or require an exact version match for a tag."""
    if not VERSION.fullmatch(version):
        raise ValueError("Unsafe package version")
    if ref_type == "branch" and ref_name == "main" and SHA.fullmatch(sha):
        return f"main-{sha[:7].lower()}"
    if ref_type == "tag" and ref_name == f"v{version}":
        return ref_name
    raise ValueError("Expected main with a commit SHA or a tag matching __version__")


def _cache_asset(match: re.Match[str], version: str) -> str:
    url = html.unescape(match["url"])
    parts = urlsplit(url)
    if (
        parts.scheme
        or parts.netloc
        or parts.path.startswith("/")
        or not parts.path.lower().endswith((".css", ".js"))
    ):
        return match[0]
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key != "v"
    ]
    query.append(("v", version))
    updated = html.escape(
        urlunsplit(parts._replace(query=urlencode(query))),
        quote=True,
    )
    return f"{match['attr']}={match['quote']}{updated}{match['quote']}"


def stamp_site(site: Path, version: str) -> int:
    """Stamp HTML pages and refresh relative asset URLs, safely on repeated runs."""
    if not (
        VERSION.fullmatch(version.removeprefix("v"))
        or re.fullmatch(r"main-[0-9a-f]{7}", version)
    ):
        raise ValueError("Unsafe site version")
    pages = list(site.rglob("*.html"))
    if not pages or not (site / "index.html").is_file():
        raise ValueError("Expected a built MkDocs site with index.html")
    badge = (
        '<!-- ofb-site-version:start --><div class="site-build-version">'
        f"Documentation build: {html.escape(version)}</div><!-- ofb-site-version:end -->"
    )
    for page in pages:
        source = page.read_text(encoding="utf-8")
        if "</body>" not in source:
            raise ValueError(f"Missing body closing tag in {page}")
        source = BADGE.sub("", source)
        source = ASSET.sub(lambda match: _cache_asset(match, version), source)
        page.write_text(
            source.replace("</body>", badge + "</body>"),
            encoding="utf-8",
            newline="\n",
        )
    return len(pages)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site-dir", type=Path, default=ROOT / "build/site")
    parser.add_argument("--ref-type", default=os.environ.get("GITHUB_REF_TYPE", ""))
    parser.add_argument("--ref-name", default=os.environ.get("GITHUB_REF_NAME", ""))
    parser.add_argument("--sha", default=os.environ.get("GITHUB_SHA", ""))
    args = parser.parse_args()
    try:
        version = resolve_version(
            args.ref_type,
            args.ref_name,
            args.sha,
            package_version(),
        )
        count = stamp_site(args.site_dir, version)
    except (OSError, ValueError, SyntaxError) as exc:
        parser.error(str(exc))
    print(f"Stamped {count} pages with {version}")


if __name__ == "__main__":
    main()
