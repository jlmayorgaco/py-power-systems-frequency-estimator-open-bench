"""Small, metadata-only helpers for describing a local lab environment."""

from __future__ import annotations

from importlib import metadata
import re
import sys

CORE_DISTRIBUTIONS = (
    "numpy",
    "pandas",
    "pydantic",
    "typer",
    "simpy",
    "matplotlib",
    "scipy",
    "jinja2",
    "psutil",
    "pyyaml",
    "rich",
    "threadpoolctl",
)


def _canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def version_lock(extra: tuple[str, ...] = ()) -> dict[str, str]:
    """Return installed versions for Python, this package, and runtime dependencies.

    ``extra`` accepts distribution names only; paths and direct URLs are rejected.
    Optional packages are never imported.
    """
    names = {_canonical(name) for name in CORE_DISTRIBUTIONS}
    for name in extra:
        if not name or "://" in name or "/" in name or "\\" in name:
            raise ValueError("Additional requirements must be distribution names")
        canonical = _canonical(name)
        if canonical in {"python", "openfreqbench"} or not re.fullmatch(
            r"[a-z0-9]+(?:-[a-z0-9]+)*",
            canonical,
        ):
            raise ValueError("Additional requirements must be distribution names")
        names.add(canonical)
    from openfreqbench._version import __version__

    package_version = __version__
    result = {
        "python": ".".join(map(str, sys.version_info[:3])),
        "openfreqbench": package_version,
    }
    for name in sorted(names):
        try:
            result[name] = metadata.version(name)
        except metadata.PackageNotFoundError as exc:
            raise ValueError(f"Required distribution is missing: {name}") from exc
    return dict(sorted(result.items()))
