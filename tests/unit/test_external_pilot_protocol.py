"""The pilot requires an independent integrity check before any acceptance."""

from pathlib import Path


def test_external_replication_gates():
    text = (Path(__file__).parents[2] / "docs/next/external_pilot.md").read_text(
        encoding="utf8",
    )
    for requirement in (
        "consent",
        "retention",
        "study owner",
        "replicator",
        "SHA-256",
        "declared tolerance",
        "elapsed time",
        "version mismatch blocks",
        "Decision by coordinator",
        "--no-index",
        "ofb study verify-bundle",
        "ofb study compare",
    ):
        assert requirement in text
    assert text.index("ofb study verify-bundle") < text.index("ofb study report")
