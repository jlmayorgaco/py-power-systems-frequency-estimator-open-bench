import base64

import pytest
from scripts import review243 as r

serialization = pytest.importorskip("cryptography.hazmat.primitives.serialization")
Ed25519PrivateKey = pytest.importorskip(
    "cryptography.hazmat.primitives.asymmetric.ed25519",
).Ed25519PrivateKey


def fixture(root, rerun=False):
    (root / "evidence").mkdir()
    key = Ed25519PrivateKey.generate()
    pub = key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    (root / "reviewer.pem").write_bytes(pub)
    ev = dict(
        schema="scores243-v1",
        protocol="timing221-v1",
        engine="ofb-v1",
        blocks=[
            dict(count=100, squared_error_sum=4.0),
            dict(count=100, squared_error_sum=4.0),
        ],
    )
    raw = r.encode(ev)
    (root / "evidence/e1.json").write_bytes(raw)
    if rerun:
        (root / "evidence/e1.rerun.json").write_bytes(raw)
    m = dict(
        schema="review243-v1",
        id="submission1",
        domain="abc",
        protocol="timing221-v1",
        engine="ofb-v1",
        method="crossing",
        version="v1",
        evidence_id="e1",
        evidence_sha256=r.digest(raw),
        rmse_hz=0.2,
        license="CC0-1.0",
        failures=0,
        contact_consent=False,
        publication_consent=True,
    )
    (root / "manifest.json").write_bytes(r.encode(m))
    index = dict(
        schema="review-index243-v1",
        protocol=m["protocol"],
        engine=m["engine"],
        entries={
            "e1": dict(
                sha256=r.digest(raw),
                domain="abc",
                method="crossing",
                version="v1",
                state="reviewed",
                failures=0,
                rerun_sha256=r.digest(raw) if rerun else None,
            ),
        },
    )
    data = r.encode(index)
    (root / "index.json").write_bytes(data)
    (root / "index.sig").write_bytes(base64.b64encode(key.sign(data)))
    return m, index


def test_preview_accept_withdraw(tmp_path):
    m, _ = fixture(tmp_path)
    index, h = r.signed_index(tmp_path, "index.json", "index.sig", "reviewer.pem")
    preview = r.review(tmp_path, "manifest.json", index, h)
    assert preview["badges"]["independently_rescored"]
    assert not preview["badges"]["full_reproduction"]
    assert not (tmp_path / "ledger.jsonl").exists()
    r.review(tmp_path, "manifest.json", index, h, "accept", m["id"])
    with pytest.raises(ValueError, match="Duplicate"):
        r.review(tmp_path, "manifest.json", index, h, "accept", m["id"])
    r.withdraw(tmp_path, m["id"])
    assert not r.ledger(tmp_path)[1]
    with pytest.raises(ValueError, match="withdrawn"):
        r.review(tmp_path, "manifest.json", index, h, "accept", m["id"])
    ledger = tmp_path / "ledger.jsonl"
    ledger.write_bytes(ledger.read_bytes().replace(b"submission1", b"submission2"))
    with pytest.raises(ValueError, match="checksum"):
        r.ledger(tmp_path)


def test_forgery_and_schema(tmp_path):
    m, index = fixture(tmp_path, True)
    assert r.assess(tmp_path, m, index)["full_reproduction"]
    with pytest.raises(ValueError, match="Forged"):
        r.assess(tmp_path, dict(m, rmse_hz=0.01), index)
    for bad in (
        dict(m, raw_samples=[1]),
        dict(m, evidence_id="../secret"),
        dict(m, publication_consent="yes"),
    ):
        with pytest.raises(ValueError):
            r.validate(bad)
    with pytest.raises(ValueError, match="stale"):
        r.assess(tmp_path, dict(m, engine="old"), index)
    index["entries"]["e1"]["state"] = "withdrawn"
    with pytest.raises(ValueError, match="withdrawn"):
        r.assess(tmp_path, m, index)


def test_signed_index_and_paths(tmp_path):
    fixture(tmp_path)
    (tmp_path / "index.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="signature"):
        r.signed_index(tmp_path, "index.json", "index.sig", "reviewer.pem")
    for path in ("../outside", "/absolute", "a\\b"):
        with pytest.raises(ValueError):
            r.safe_path(tmp_path, path)
    (tmp_path / "large").write_bytes(b"a" * 20)
    with pytest.raises(ValueError, match="size"):
        r.read(tmp_path, "large", 10)


def test_consent_and_receipt(tmp_path):
    m, index = fixture(tmp_path, True)
    (tmp_path / "evidence/e1.rerun.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="receipt"):
        r.assess(tmp_path, m, index)
    index["entries"]["e1"]["rerun_sha256"] = None
    (tmp_path / "manifest.json").write_bytes(
        r.encode(dict(m, publication_consent=False)),
    )
    with pytest.raises(ValueError, match="consent"):
        r.review(tmp_path, "manifest.json", index, "0" * 64, "accept", m["id"])


def test_quota_and_correction(tmp_path, monkeypatch):
    m, index = fixture(tmp_path)
    monkeypatch.setattr(r, "QUOTA", 1)
    r.review(tmp_path, "manifest.json", index, "0" * 64, "accept", m["id"])
    ev = dict(
        schema="scores243-v1",
        protocol=m["protocol"],
        engine=m["engine"],
        blocks=[dict(count=100, squared_error_sum=9.0)],
    )
    raw = r.encode(ev)
    (tmp_path / "evidence/e2.json").write_bytes(raw)
    index["entries"]["e2"] = dict(index["entries"]["e1"], sha256=r.digest(raw))
    m2 = dict(
        m,
        id="submission2",
        evidence_id="e2",
        evidence_sha256=r.digest(raw),
        rmse_hz=0.3,
    )
    (tmp_path / "second.json").write_bytes(r.encode(m2))
    with pytest.raises(ValueError, match="quota"):
        r.review(tmp_path, "second.json", index, "0" * 64, "accept", m2["id"])
    r.review(tmp_path, "second.json", index, "0" * 64, "correct", m2["id"], m["id"])
    assert set(r.ledger(tmp_path)[1]) == {m2["id"]}


def test_failure_binding_and_correction_identity(tmp_path):
    m, index = fixture(tmp_path)
    with pytest.raises(ValueError, match="Failure count"):
        r.assess(tmp_path, dict(m, failures=123), index)
    r.review(tmp_path, "manifest.json", index, "0" * 64, "accept", m["id"])
    raw = r.encode(
        dict(
            schema="scores243-v1",
            protocol=m["protocol"],
            engine=m["engine"],
            blocks=[dict(count=100, squared_error_sum=9.0)],
        ),
    )
    (tmp_path / "evidence/e2.json").write_bytes(raw)
    index["entries"]["e2"] = dict(
        index["entries"]["e1"],
        sha256=r.digest(raw),
        method="other",
    )
    m2 = dict(
        m,
        id="submission2",
        method="other",
        evidence_id="e2",
        evidence_sha256=r.digest(raw),
        rmse_hz=0.3,
    )
    (tmp_path / "second.json").write_bytes(r.encode(m2))
    with pytest.raises(ValueError, match="Correction"):
        r.review(tmp_path, "second.json", index, "0" * 64, "correct", m2["id"], m["id"])
    assert set(r.ledger(tmp_path)[1]) == {m["id"]}


def test_ledger_rejects_inconsistent_badge_even_with_rehashed_chain(tmp_path):
    m, index = fixture(tmp_path)
    r.review(tmp_path, "manifest.json", index, "0" * 64, "accept", m["id"])
    path = tmp_path / "ledger.jsonl"
    item = r.decode(path.read_bytes())
    item["event"]["badges"]["score_hz"] = 42
    item["sha256"] = r.digest(
        r.encode({"event": item["event"], "previous": item["previous"]}),
    )
    path.write_bytes(r.encode(item) + b"\n")
    with pytest.raises(ValueError, match="badges"):
        r.ledger(tmp_path)
