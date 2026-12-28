"""Fail-closed selection of the optional signed 0.5.0 Pages guide."""

from __future__ import annotations

import re


def select_guide(
    *,
    event: str,
    main_sha: str,
    remote_oid: str,
    local_oid: str,
    tag_commit: str,
    pinned_oid: str = "",
    pinned_commit: str = "",
    ancestor: bool = False,
) -> str:
    """Return the tag object OID, or empty for an allowed pre-tag push.

    Ref values are captured by the workflow from its remote and full checkout.
    No pin allows the exact release commit only. Descendant builds need paired
    repository-variable pins for the reviewed tag object and target commit.
    """
    any_pin = bool(pinned_oid or pinned_commit)
    if any_pin and not (pinned_oid and pinned_commit):
        raise ValueError("both v0.5.0 Pages pins must be set together")
    if not re.fullmatch(r"[0-9a-f]{40}", main_sha):
        raise ValueError("invalid main SHA")
    if any_pin:
        if not re.fullmatch(r"[0-9a-f]{40}", pinned_oid):
            raise ValueError("invalid pinned tag object ID")
        if not re.fullmatch(r"[0-9a-f]{40}", pinned_commit):
            raise ValueError("invalid pinned tag commit")
    if not remote_oid:
        if any_pin:
            raise ValueError("pinned v0.5.0 tag is missing remotely")
        if event != "push" or local_oid or tag_commit:
            raise ValueError("only a tag-free pre-tag push may omit the guide")
        return ""
    for name, value in (
        ("remote tag object ID", remote_oid),
        ("local tag object ID", local_oid),
        ("tag commit", tag_commit),
    ):
        if not re.fullmatch(r"[0-9a-f]{40}", value):
            raise ValueError(f"invalid {name}")
    if remote_oid != local_oid:
        raise ValueError("local and remote tag object IDs differ")
    if any_pin:
        if remote_oid != pinned_oid or tag_commit != pinned_commit:
            raise ValueError("v0.5.0 tag no longer matches its reviewed pins")
        if not ancestor:
            raise ValueError("pinned tag commit is not an ancestor of main")
    elif tag_commit != main_sha:
        raise ValueError("descendant guide builds require reviewed tag pins")
    return remote_oid
