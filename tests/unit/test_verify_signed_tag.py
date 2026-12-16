"""Verify local tag checks with a simulated Git and gitsign process."""

import hashlib
from pathlib import Path
import subprocess

import pytest
from scripts import verify_signed_tag as verifier

SHA = "a" * 40
TAG = "v0.2.0"
VERSION = b'__version__ = "0.2.0"\n'


def _tag() -> bytes:
    return (
        f"object {SHA}\ntype commit\ntag {TAG}\n"
        "tagger Example <example@example.org> 1700000000 +0000\n\n"
        "Release\n-----BEGIN SIGNATURE-----\nfixture\n"
    ).encode()


@pytest.mark.parametrize(
    "before,after",
    [
        (f"object {SHA}".encode(), b"object " + b"b" * 40),
        (b"type commit", b"type tree"),
        (b"tag v0.2.0", b"tag v0.1.0"),
        (b"type commit", b"type commit\ntype commit"),
        (b"tagger Example", b"tag v0.2.0\ntagged Example"),
    ],
)
def test_rejects_mismatched_and_duplicate_headers(before: bytes, after: bytes) -> None:
    with pytest.raises(ValueError):
        verifier._validate_tag(_tag().replace(before, after), TAG, SHA)


def _mock_git(
    tmp_path: Path,
    monkeypatch,
    *,
    reject: bool = False,
    move_head: bool = False,
):
    root = tmp_path / "checkout"
    version = root / "src/openfreqbench/_version.py"
    version.parent.mkdir(parents=True)
    version.write_bytes(VERSION)
    objects = tmp_path / "objects"
    objects.mkdir()
    tag_file = tmp_path / "tag.object"
    tag_file.write_bytes(_tag())
    calls = []
    heads = 0

    def run(args: list[str], cwd: Path, data: bytes | None = None) -> bytes:
        nonlocal heads
        calls.append((args, cwd))
        if args[:3] == ["git", "rev-parse", "--verify"]:
            heads += 1
            return ("b" * 40 if move_head and heads > 1 else SHA).encode()
        if args[:3] == ["git", "cat-file", "-t"]:
            return b"commit\n"
        if args[:3] == ["git", "cat-file", "blob"]:
            return VERSION
        if args[:3] == ["git", "rev-parse", "--path-format=absolute"]:
            return str(objects).encode()
        if args[:2] == ["git", "init"]:
            assert "--bare" not in args
            (Path(args[-1]) / ".git/objects/info").mkdir(parents=True)
        if args[:2] == ["git", "hash-object"]:
            assert data is not None
            return (
                hashlib.sha1(f"tag {len(data)}\0".encode() + data).hexdigest().encode()
            )
        if args[0] == "gitsign":
            alternate = (cwd / ".git/objects/info/alternates").read_bytes()
            assert alternate == objects.as_posix().encode("utf8") + b"\n"
            if reject:
                raise subprocess.CalledProcessError(1, args)
        return b""

    monkeypatch.setattr(verifier, "_run", run)
    return root, tag_file, calls


def test_verifies_in_isolation_without_install(tmp_path, monkeypatch) -> None:
    root, tag_file, calls = _mock_git(tmp_path, monkeypatch)
    oid = verifier.verify_signed_tag(tag_file, tag=TAG, sha=SHA, root=root)
    assert len(oid) == 40
    sign = next(i for i, (args, _) in enumerate(calls) if args[0] == "gitsign")
    assert calls[sign][1] != root
    assert calls[sign][0] == [
        "gitsign",
        "verify-tag",
        TAG,
        "--certificate-identity",
        verifier.IDENTITY,
        "--certificate-oidc-issuer",
        verifier.ISSUER,
    ]
    assert not any(
        cwd == root and args[:2] in (["git", "hash-object"], ["git", "update-ref"])
        for args, cwd in calls
    )


def test_install_only_after_success_with_create_only_ref(tmp_path, monkeypatch) -> None:
    root, tag_file, calls = _mock_git(tmp_path, monkeypatch)
    oid = verifier.verify_signed_tag(
        tag_file,
        tag=TAG,
        sha=SHA,
        root=root,
        install=True,
    )
    verify_index = next(i for i, (args, _) in enumerate(calls) if args[0] == "gitsign")
    write_index = next(
        i
        for i, (args, cwd) in enumerate(calls)
        if cwd == root and args[:2] == ["git", "hash-object"]
    )
    assert verify_index < write_index
    assert calls[-1] == (["git", "update-ref", f"refs/tags/{TAG}", oid, "0" * 40], root)


@pytest.mark.parametrize("reject,move_head", [(True, False), (False, True)])
def test_failed_verification_or_moved_head_never_writes_checkout(
    tmp_path,
    monkeypatch,
    reject,
    move_head,
) -> None:
    root, tag_file, calls = _mock_git(
        tmp_path,
        monkeypatch,
        reject=reject,
        move_head=move_head,
    )
    with pytest.raises((subprocess.CalledProcessError, ValueError)):
        verifier.verify_signed_tag(tag_file, tag=TAG, sha=SHA, root=root, install=True)
    assert not any(
        cwd == root and args[:2] in (["git", "hash-object"], ["git", "update-ref"])
        for args, cwd in calls
    )
