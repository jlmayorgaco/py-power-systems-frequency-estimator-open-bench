"""Local, opt-in compact evidence review. No network or numerical execution."""

from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re

DOMAINS = ("analytical", "abc", "reconstructed", "phasor", "pmu", "measurement")
LICENSES = ("CC0-1.0", "CC-BY-4.0", "MIT", "Apache-2.0")
FIELDS = {
    "schema",
    "id",
    "domain",
    "protocol",
    "engine",
    "method",
    "version",
    "evidence_id",
    "evidence_sha256",
    "rmse_hz",
    "license",
    "failures",
    "contact_consent",
    "publication_consent",
}
TOKEN = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}\Z")
HEX = re.compile(r"[0-9a-f]{64}\Z")
MANIFEST_LIMIT = 16384
EVIDENCE_LIMIT = 262144
INDEX_LIMIT = 1048576
LEDGER_LIMIT = 1048576
QUOTA = 10


def encode(obj):
    return json.dumps(
        obj,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def digest(data):
    return sha256(data).hexdigest()


def unique(pairs):
    obj = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError("Duplicate JSON key")
        obj[k] = v
    return obj


def decode(data):
    def invalid(_):
        raise ValueError("Non-finite JSON")

    return json.loads(data, object_pairs_hook=unique, parse_constant=invalid)


def safe_path(root, name):
    root = Path(root).resolve()
    p = Path(name)
    if (
        p.is_absolute()
        or not p.parts
        or any(x in (".", "..") for x in p.parts)
        or "\\" in str(name)
    ):
        raise ValueError("Unsafe relative path")
    path = root / p
    if not path.resolve().is_relative_to(root):
        raise ValueError("Path escapes workspace")
    current = root
    for part in p.parts:
        current /= part
        if current.is_symlink():
            raise ValueError("Symlink paths are forbidden")
    return path


def read(root, name, limit):
    p = safe_path(root, name)
    if not p.is_file():
        raise ValueError("Required local file is absent")
    with p.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("File exceeds size limit")
    return data


def token(value):
    return isinstance(value, str) and TOKEN.fullmatch(value) is not None


def checksum(value):
    return isinstance(value, str) and HEX.fullmatch(value) is not None


def number(value):
    try:
        return type(value) in (float, int) and math.isfinite(value) and value >= 0
    except OverflowError:
        return False


def validate(m):
    if not isinstance(m, dict) or set(m) != FIELDS or m["schema"] != "review243-v1":
        raise ValueError("Unknown or missing manifest fields")
    if not all(
        token(m[k])
        for k in ("id", "protocol", "engine", "method", "version", "evidence_id")
    ):
        raise ValueError("Invalid identifier")
    if (
        m["domain"] not in DOMAINS
        or m["license"] not in LICENSES
        or not checksum(m["evidence_sha256"])
    ):
        raise ValueError("Invalid domain, license or checksum")
    if (
        not number(m["rmse_hz"])
        or type(m["failures"]) is not int
        or not 0 <= m["failures"] <= 1000000
    ):
        raise ValueError("Invalid score or failure count")
    if (
        type(m["contact_consent"]) is not bool
        or type(m["publication_consent"]) is not bool
    ):
        raise ValueError("Explicit boolean consent required")
    return m


def signed_index(root, index, signature, public_key):
    raw = read(root, index, INDEX_LIMIT)
    sig = base64.b64decode(read(root, signature, 4096), validate=True)
    key = read(root, public_key, 16384)
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        from cryptography.hazmat.primitives.serialization import load_pem_public_key
    except ImportError as exc:
        raise RuntimeError("Install cryptography to verify the reviewed index") from exc
    pub = load_pem_public_key(key)
    if not isinstance(pub, Ed25519PublicKey):
        raise ValueError("Expected Ed25519 public key")
    try:
        pub.verify(sig, raw)
    except InvalidSignature as exc:
        raise ValueError("Invalid index signature") from exc
    obj = decode(raw)
    if (
        not isinstance(obj, dict)
        or set(obj) != {"schema", "protocol", "engine", "entries"}
        or obj["schema"] != "review-index243-v1"
    ):
        raise ValueError("Invalid reviewed index")
    if (
        not token(obj["protocol"])
        or not token(obj["engine"])
        or not isinstance(obj["entries"], dict)
    ):
        raise ValueError("Invalid index identifiers")
    return obj, digest(raw)


def assess(root, m, index):
    validate(m)
    if m["protocol"] != index["protocol"] or m["engine"] != index["engine"]:
        raise ValueError("Protocol mismatch or stale engine")
    entry = index["entries"].get(m["evidence_id"])
    keys = {
        "sha256",
        "domain",
        "method",
        "version",
        "state",
        "rerun_sha256",
        "failures",
    }
    if (
        not isinstance(entry, dict)
        or set(entry) != keys
        or entry["state"] != "reviewed"
    ):
        raise ValueError("Evidence is absent, withdrawn or unreviewed")
    if (
        any(entry[k] != m[k] for k in ("domain", "method", "version"))
        or entry["sha256"] != m["evidence_sha256"]
    ):
        raise ValueError("Evidence metadata mismatch")
    if type(entry["failures"]) is not int or entry["failures"] != m["failures"]:
        raise ValueError("Failure count differs from reviewed index")
    raw = read(root, f"evidence/{m['evidence_id']}.json", EVIDENCE_LIMIT)
    if digest(raw) != m["evidence_sha256"]:
        raise ValueError("Evidence checksum mismatch")
    evidence = decode(raw)
    if not isinstance(evidence, dict) or set(evidence) != {
        "schema",
        "protocol",
        "engine",
        "blocks",
    }:
        raise ValueError("Invalid compact evidence")
    if evidence["schema"] != "scores243-v1" or any(
        evidence[k] != m[k] for k in ("protocol", "engine")
    ):
        raise ValueError("Evidence protocol or engine mismatch")
    blocks = evidence["blocks"]
    if not isinstance(blocks, list) or not 1 <= len(blocks) <= 10000:
        raise ValueError("Invalid block count")
    total = 0
    ss = 0.0
    for b in blocks:
        if not isinstance(b, dict) or set(b) != {"count", "squared_error_sum"}:
            raise ValueError("Raw records or unknown fields forbidden")
        if (
            type(b["count"]) is not int
            or not 1 <= b["count"] <= 1000000000
            or not number(b["squared_error_sum"])
        ):
            raise ValueError("Invalid sufficient statistics")
        total += b["count"]
        ss += b["squared_error_sum"]
    if not math.isfinite(ss):
        raise ValueError("Score overflow")
    score = math.sqrt(ss / total)
    if not math.isclose(score, m["rmse_hz"], rel_tol=1e-8, abs_tol=1e-10):
        raise ValueError("Forged or mismatched score")
    reproduced = False
    if entry["rerun_sha256"] is not None:
        if not checksum(entry["rerun_sha256"]):
            raise ValueError("Invalid rerun receipt")
        # The signed index attests an independent rerun. Verify the retained result.
        rerun = read(root, f"evidence/{m['evidence_id']}.rerun.json", EVIDENCE_LIMIT)
        if digest(rerun) != entry["rerun_sha256"] or decode(rerun) != evidence:
            raise ValueError("Independent rerun receipt mismatch")
        reproduced = True
    return dict(
        schema_valid=True,
        independently_rescored=True,
        full_reproduction=reproduced,
        score_hz=score,
        samples=total,
    )


def ledger(root):
    p = safe_path(root, "ledger.jsonl")
    if not p.exists():
        return [], {}
    raw = read(root, "ledger.jsonl", LEDGER_LIMIT)
    events, active, used, used_evidence = [], {}, set(), set()
    previous = "0" * 64
    for line in raw.splitlines():
        item = decode(line)
        if set(item) != {"event", "previous", "sha256"} or item["previous"] != previous:
            raise ValueError("Broken ledger chain")
        body = {"event": item["event"], "previous": previous}
        if digest(encode(body)) != item["sha256"]:
            raise ValueError("Ledger checksum mismatch")
        event = item["event"]
        action = event["action"]
        if action in ("accept", "correct"):
            if set(event) != {
                "action",
                "manifest",
                "badges",
                "index_sha256",
                "replaces",
            }:
                raise ValueError("Invalid ledger event fields")
            if not checksum(event["index_sha256"]):
                raise ValueError("Invalid ledger index binding")
            m = validate(event["manifest"])
            b = event["badges"]
            if (
                not isinstance(b, dict)
                or set(b)
                != {
                    "schema_valid",
                    "independently_rescored",
                    "full_reproduction",
                    "score_hz",
                    "samples",
                }
                or b["schema_valid"] is not True
                or b["independently_rescored"] is not True
                or type(b["full_reproduction"]) is not bool
                or not number(b["score_hz"])
                or not math.isclose(
                    b["score_hz"],
                    m["rmse_hz"],
                    rel_tol=1e-8,
                    abs_tol=1e-10,
                )
                or type(b["samples"]) is not int
                or b["samples"] < 1
                or not m["publication_consent"]
            ):
                raise ValueError("Invalid ledger badges or consent")
            if m["id"] in used or m["evidence_sha256"] in used_evidence:
                raise ValueError("Duplicate ledger entry")
            if action == "correct":
                old = active.get(event["replaces"])
                if old is None or any(
                    old[k] != m[k] for k in ("domain", "protocol", "engine", "method")
                ):
                    raise ValueError("Invalid correction history")
                del active[event["replaces"]]
            elif event.get("replaces") is not None:
                raise ValueError("Invalid acceptance history")
            active[m["id"]] = m
            used.add(m["id"])
            used_evidence.add(m["evidence_sha256"])
        elif action == "withdraw":
            if set(event) != {"action", "id"} or not token(event["id"]):
                raise ValueError("Invalid withdrawal event")
            if event["id"] not in active:
                raise ValueError("Invalid withdrawal history")
            del active[event["id"]]
        else:
            raise ValueError("Unknown ledger action")
        events.append(event)
        previous = item["sha256"]
    return events, active


@contextmanager
def lock(root):
    p = safe_path(root, "ledger.lock")
    fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        os.close(fd)
        yield
    finally:
        p.unlink()


def append(root, event):
    p = safe_path(root, "ledger.jsonl")
    old = read(root, "ledger.jsonl", LEDGER_LIMIT) if p.exists() else b""
    previous = decode(old.splitlines()[-1])["sha256"] if old else "0" * 64
    body = {"event": event, "previous": previous}
    line = encode({**body, "sha256": digest(encode(body))}) + b"\n"
    if len(old) + len(line) > LEDGER_LIMIT:
        raise ValueError("Ledger retention limit reached; archive locally under review")
    with p.open("ab") as stream:
        stream.write(line)
        stream.flush()
        os.fsync(stream.fileno())


def review(
    root,
    manifest,
    index,
    index_hash,
    action="preview",
    identity=None,
    replaces=None,
):
    if not checksum(index_hash):
        raise ValueError("Invalid index binding")
    m = validate(decode(read(root, manifest, MANIFEST_LIMIT)))
    badges = assess(root, m, index)
    if action == "preview":
        events, active = ledger(root)
        return dict(
            manifest=m,
            badges=badges,
            action=action,
            replaces=replaces,
            index_sha256=index_hash,
            active_count=len(active),
            network_transfer=False,
        )
    if action not in ("accept", "correct") or identity != m["id"]:
        raise ValueError("Explicit matching acceptance ID required")
    if not m["publication_consent"]:
        raise ValueError("Publication consent required")
    with lock(root):
        events, active = ledger(root)
        prior = [e["manifest"] for e in events if e["action"] in ("accept", "correct")]
        if any(
            p["id"] == m["id"] or p["evidence_sha256"] == m["evidence_sha256"]
            for p in prior
        ):
            raise ValueError("Duplicate or withdrawn submission")
        if action == "correct":
            if replaces not in active or any(
                active[replaces][k] != m[k]
                for k in ("domain", "protocol", "engine", "method")
            ):
                raise ValueError(
                    "Correction requires active entry with same domain, protocol, engine and method",
                )
        elif replaces is not None:
            raise ValueError("Use correction for replacement")
        count = sum(p["domain"] == m["domain"] for p in active.values()) - int(
            action == "correct",
        )
        if count >= QUOTA:
            raise ValueError("Domain quota exceeded")
        event = dict(
            action=action,
            manifest=m,
            badges=badges,
            index_sha256=index_hash,
            replaces=replaces,
        )
        append(root, event)
    return dict(action=action, id=identity, badges=badges, network_transfer=False)


def withdraw(root, identity):
    if not token(identity):
        raise ValueError("Invalid withdrawal ID")
    with lock(root):
        _, active = ledger(root)
        if identity not in active:
            raise ValueError("Submission is not active")
        append(root, dict(action="withdraw", id=identity))
    return dict(action="withdraw", id=identity, network_transfer=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("preview", "accept", "correct"):
        p = sub.add_parser(action)
        p.add_argument("--manifest", required=True)
        p.add_argument("--index", required=True)
        p.add_argument("--signature", required=True)
        p.add_argument("--public-key", required=True)
        if action != "preview":
            p.add_argument("--accept", required=True)
        if action == "correct":
            p.add_argument("--replaces", required=True)
    sub.add_parser("withdraw").add_argument("--confirm", required=True)
    args = parser.parse_args()
    try:
        if args.action == "withdraw":
            result = withdraw(args.workspace, args.confirm)
        else:
            index, h = signed_index(
                args.workspace,
                args.index,
                args.signature,
                args.public_key,
            )
            result = review(
                args.workspace,
                args.manifest,
                index,
                h,
                args.action,
                getattr(args, "accept", None),
                getattr(args, "replaces", None),
            )
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, OSError, RuntimeError, KeyError, TypeError) as exc:
        parser.exit(2, f"Review rejected: {exc}\n")


if __name__ == "__main__":
    main()
