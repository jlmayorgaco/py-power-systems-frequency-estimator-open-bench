"""Evidence is rescorable independently of browser scheduling and code."""

import base64
import json

import pytest
from scripts import review243
from scripts.review243 import validate
from scripts.verify_lab import CONTROLS, ENGINE, decode, draft, verify


def evidence():
    return dict(
        protocol="241-v1",
        scope="exploratory",
        total=1,
        complete=True,
        engine=ENGINE,
        methods=CONTROLS,
        scenario="jump",
        spec=None,
        candidate=None,
        trials=[
            dict(
                id=0,
                samples=[[60.0] * 5000, [61.0] * 5000],
                score=dict(shared=5000, valid=[5000, 5000], rmse=[0.0, 1.0]),
            ),
        ],
    )


def test_scores_private_by_default(tmp_path):
    data = evidence()
    assert verify(data)["delta_hz"] == [0.0, 1.0]
    folder = tmp_path / "review"
    m = draft(data, folder, "CC0-1.0")
    assert not validate(m)["publication_consent"]
    assert m["rmse_hz"] == 1
    assert json.loads((folder / "manifest.json").read_text()) == m
    assert "samples" not in json.dumps(m)


def test_drift_and_incomplete():
    data = evidence()
    data["total"] = 10
    with pytest.raises(ValueError):
        verify(data)
    data["complete"] = False
    assert verify(data)["missing"] == 9
    data["trials"][0]["samples"][1][4] = 60.0
    with pytest.raises(ValueError):
        verify(data)


def test_mask_withholding_and_duplicate():
    data = evidence()
    trial = data["trials"][0]
    trial["samples"][0][:251] = [None] * 251
    trial["score"] = dict(shared=4749, valid=[4749, 5000], rmse=[None, None])
    assert verify(data)["withheld"] == 1
    data.update(total=10, complete=False, trials=[trial, trial])
    with pytest.raises(ValueError):
        verify(data)


@pytest.mark.parametrize(
    "raw",
    [b'{"a":1,"a":2}', b'{"a":NaN}', b'{"a":Infinity}', b'{"a":1e999}'],
)
def test_json_decoder_rejects_duplicate_and_nonfinite_values(raw):
    with pytest.raises(ValueError):
        decode(raw)


@pytest.mark.parametrize("valid", [[True, 5000], [5000.0, 5000], [5000]])
def test_score_valid_counts_require_exact_integer_shape(valid):
    data = evidence()
    data["trials"][0]["score"]["valid"] = valid
    with pytest.raises(ValueError):
        verify(data)


@pytest.mark.parametrize("size", [4999, 5001])
def test_sample_rows_require_exact_file_protocol_length(size):
    data = evidence()
    data["trials"][0]["samples"][1] = [61.0] * size
    with pytest.raises(ValueError):
        verify(data)


def test_draft_roundtrips_into_signed_review_fixture(tmp_path):
    serialization = pytest.importorskip("cryptography.hazmat.primitives.serialization")
    ed25519 = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ed25519")
    output = tmp_path / "draft"
    manifest = draft(evidence(), output, "CC0-1.0")
    evidence_path = output / "evidence" / f"{manifest['evidence_id']}.json"
    assert evidence_path.is_file()

    key = ed25519.Ed25519PrivateKey.generate()
    public = key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    (tmp_path / "reviewer.pem").write_bytes(public)
    entry = dict(
        sha256=manifest["evidence_sha256"],
        domain=manifest["domain"],
        method=manifest["method"],
        version=manifest["version"],
        state="reviewed",
        rerun_sha256=None,
        failures=manifest["failures"],
    )
    index = dict(
        schema="review-index243-v1",
        protocol=manifest["protocol"],
        engine=manifest["engine"],
        entries={manifest["evidence_id"]: entry},
    )
    raw = review243.encode(index)
    (tmp_path / "index.json").write_bytes(raw)
    (tmp_path / "index.sig").write_bytes(base64.b64encode(key.sign(raw)))
    signed, index_hash = review243.signed_index(
        tmp_path,
        "index.json",
        "index.sig",
        "reviewer.pem",
    )
    result = review243.review(
        output,
        "manifest.json",
        signed,
        index_hash,
        action="preview",
    )
    assert result["badges"]["independently_rescored"] is True
    assert result["badges"]["score_hz"] == pytest.approx(manifest["rmse_hz"])
    assert result["network_transfer"] is False
    assert manifest["contact_consent"] is False
    assert manifest["publication_consent"] is False
