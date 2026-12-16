"""Verify a signed tag object locally and optionally create its local ref."""

from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
IDENTITY = (
    "https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/"
    ".github/workflows/sign-tag.yml@refs/heads/main"
)
ISSUER = "https://token.actions.githubusercontent.com"
ZERO = "0" * 40


def _run(args: list[str], cwd: Path, data: bytes | None = None) -> bytes:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("GIT_", "GITSIGN_", "SIGSTORE_"))
    }
    env.update(
        {
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_NO_REPLACE_OBJECTS": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "core.hooksPath",
            "GIT_CONFIG_VALUE_0": os.devnull,
        },
    )
    return subprocess.run(
        args,
        cwd=cwd,
        input=data,
        capture_output=True,
        env=env,
        check=True,
    ).stdout


def _validate_tag(data: bytes, tag: str, sha: str) -> None:
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        raise ValueError("expected a stable tag vX.Y.Z")
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("expected a lowercase 40-character commit SHA")
    if len(data) > 1_048_576 or b"\x00" in data:
        raise ValueError("invalid tag object size or contents")
    header, separator, message = data.partition(b"\n\n")
    if not separator or not message or b"\r" in header:
        raise ValueError("invalid tag object header")
    lines = header.split(b"\n")
    expected = [f"object {sha}".encode(), b"type commit", f"tag {tag}".encode()]
    if len(lines) != 4 or lines[:3] != expected:
        raise ValueError(
            "tag object header does not match the requested commit and tag",
        )
    if not re.fullmatch(rb"tagger [^<>\n]+ <[^<>\n]+> \d+ [+-]\d{4}", lines[3]):
        raise ValueError("invalid or duplicate tagger header")


def _version(source: bytes) -> str:
    matches: list[bytes] = re.findall(
        rb'^__version__\s*=\s*"(\d+\.\d+\.\d+(?:\.dev0)?)"\s*$',
        source,
        re.M,
    )
    if len(matches) != 1:
        raise ValueError("expected one literal package version")
    return matches[0].decode("ascii")


def verify_signed_tag(
    path: Path,
    *,
    tag: str,
    sha: str,
    install: bool = False,
    root: Path = ROOT,
) -> str:
    """Verify in an isolated repository before optionally creating a local ref."""
    if path.stat().st_size > 1_048_576:
        raise ValueError("invalid tag object size")
    data = path.read_bytes()
    _validate_tag(data, tag, sha)
    head = _run(["git", "rev-parse", "--verify", "HEAD"], root).decode().strip()
    if head != sha or _run(["git", "cat-file", "-t", sha], root).strip() != b"commit":
        raise ValueError("requested SHA must be the checkout HEAD commit")
    committed = _run(
        ["git", "cat-file", "blob", f"{sha}:src/openfreqbench/_version.py"],
        root,
    )
    local = (root / "src/openfreqbench/_version.py").read_bytes()
    if _version(committed) != tag[1:] or _version(local) != tag[1:]:
        raise ValueError("tag does not match the committed and local package version")
    objects = (
        _run(
            ["git", "rev-parse", "--path-format=absolute", "--git-path", "objects"],
            root,
        )
        .decode()
        .strip()
    )
    if not objects or "\n" in objects or "\r" in objects:
        raise ValueError("invalid checkout object directory")
    object_id = hashlib.sha1(f"tag {len(data)}\0".encode() + data).hexdigest()
    with tempfile.TemporaryDirectory(prefix="ofb-tag-verify-") as temporary:
        base = Path(temporary)
        # Gitsign resolves tag names from a work tree. Never check out its files.
        isolated = base / "verify"
        _run(["git", "init", "--template=", str(isolated)], base)
        (isolated / ".git/objects/info/alternates").write_text(
            Path(objects).as_posix() + "\n",
            encoding="utf8",
            newline="\n",
        )
        stored = (
            _run(["git", "hash-object", "-w", "-t", "tag", "--stdin"], isolated, data)
            .decode()
            .strip()
        )
        if stored != object_id:
            raise ValueError("unexpected tag object hash")
        _run(["git", "update-ref", f"refs/tags/{tag}", object_id, ZERO], isolated)
        _run(
            [
                "gitsign",
                "verify-tag",
                tag,
                "--certificate-identity",
                IDENTITY,
                "--certificate-oidc-issuer",
                ISSUER,
            ],
            isolated,
        )
    if install:
        current = _run(["git", "rev-parse", "--verify", "HEAD"], root).decode().strip()
        if current != sha:
            raise ValueError("checkout HEAD changed during verification")
        stored = (
            _run(["git", "hash-object", "-w", "-t", "tag", "--stdin"], root, data)
            .decode()
            .strip()
        )
        if stored != object_id:
            raise ValueError("unexpected tag object hash")
        _run(["git", "update-ref", f"refs/tags/{tag}", object_id, ZERO], root)
    return object_id


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag_object", type=Path)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--install", action="store_true")
    args = parser.parse_args()
    try:
        oid = verify_signed_tag(
            args.tag_object,
            tag=args.tag,
            sha=args.sha,
            install=args.install,
        )
    except subprocess.CalledProcessError as exc:
        reason = (exc.stderr or b"").decode("utf8", errors="replace").strip()
        parser.error(reason or str(exc))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(
        f"Verified tag object {oid}"
        + (" and installed local ref" if args.install else ""),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
