# Compact evidence review · 243-v1

This optional local workflow previews and records reviewed compact manifests. It has no network client or numerical execution. Publication consent defaults to false in the client. Contact consent is a boolean and no contact details are stored.

Install `cryptography` for Ed25519 verification. The reviewer must obtain the trusted public key through a separate trusted channel. A key supplied alongside an untrusted submission establishes no trust.

```sh
python -m pip install cryptography
python -m pytest tests/test_review243.py
python -m scripts.review243 --workspace WORK preview --manifest manifest.json --index index.json --signature index.sig --public-key reviewer.pem
python -m scripts.review243 --workspace WORK accept --manifest manifest.json --index index.json --signature index.sig --public-key reviewer.pem --accept submission1
python -m scripts.review243 --workspace WORK withdraw --confirm submission1
```

Preview displays the complete manifest and badges. Acceptance requires matching ID and publication consent. Correction uses the same arguments as acceptance with `correct` and `--replaces OLD_ID`. The replacement must retain the domain, protocol, engine and method; the version may change. Withdrawal retains an audit tombstone. No action uploads data.

## Contract

The manifest contains exactly `schema`, `id`, `domain`, `protocol`, `engine`, `method`, `version`, `evidence_id`, `evidence_sha256`, `rmse_hz`, `license`, `failures`, `contact_consent` and `publication_consent`. The schema is `review243-v1`. Identifiers use lowercase ASCII letters, digits, underscores and hyphens, beginning with a letter or digit, up to 64 characters. Licenses and domains are enumerated in the script. Failure disclosure is a count. Unknown fields and duplicate JSON keys are rejected.

The signed index has schema `review-index243-v1`, a current `protocol`, current `engine` and `entries` keyed by evidence ID. Each entry contains `sha256`, `domain`, `method`, `version`, `state`, `failures` and `rerun_sha256`. The manifest failure count must match the signed entry. Only reviewed entries are accepted. The detached signature is base64 Ed25519 over the exact index bytes. Reviewers can mark entries withdrawn in a newly signed index. The reviewer controls the current protocol and engine pins.

Evidence lives at `evidence/ID.json`. Its schema is `scores243-v1` with protocol, engine and blocks containing only count and squared_error_sum. The tool recomputes pooled RMSE from these retained statistics and checks the signed checksum. The rescoring badge establishes arithmetic agreement with reviewed statistics, and does not independently establish their origin. Full reproduction requires a reviewer-attested independent rerun hash in the signed index and a matching retained `evidence/ID.rerun.json` result. The tool verifies that result against the evidence. The reviewer must actually execute and assess the rerun before signing. A client summary or hash alone earns no such badge.

## Limits and operations

Manifest, evidence and index limits are 16 KiB, 256 KiB and 1 MiB. The ledger is limited to 1 MiB and ten active entries per domain. Relative paths must remain inside the workspace and symlinks are forbidden. Duplicate IDs and evidence hashes remain forbidden after withdrawal. The ledger chains SHA-256 hashes and detects edits against a separately retained head. An attacker able to rewrite the entire ledger can recompute the chain. Archive and anchor the head under reviewer control before rotating a full ledger.

At 1,000 submissions the maximum manifest transfer is 15.625 MiB and compact evidence is 250 MiB. Index and ledger overhead are additional. No transfer is performed here. Keep numerical execution in a separately controlled environment. A Python service and indexed store become useful when concurrent reviewers, searchable histories or automated moderation exceed this local workflow.

The tests generate synthetic reviewer keys and evidence. The sample preview in `artifacts/review243` is synthetic and its key is not a production trust anchor.

The reviewer must supply the latest trusted signed index. Signature verification alone cannot detect replay of an older signed index. Index withdrawal blocks future acceptance using the updated index; use the withdrawal command to remove an already active ledger entry.

## Draft from a local lab experiment

Run `python -m scripts.verify_lab results.json --draft review-local --license CC0-1.0` on synthetic data you can distribute under that license. This requires the complete two-control experiment and 95% common coverage in each block. The generated unsigned manifest and compact pooled statistics describe the second control. The staging directory contains `manifest.json` and `evidence/<digest>.json`, matching the local review tool's evidence lookup. A reviewer can preview that manifest against a separately prepared, trusted signed index after adding the staging directory to a review workspace. Both consents default to false, so the draft cannot be accepted for publication. Nothing is submitted or entered in a reviewed index. Identifiers contain only digests. The lab displays a mean of per-block RMSEs. This distinct pooled protocol weights the squared errors by their sample counts before taking a single square root. These statistics cannot prove that the estimator actually ran.

The lab verifier rejects duplicate JSON keys and non-finite JSON constants. It checks sample arrays are exactly 5,000 values and requires exact integer valid-sample counts; booleans and floating-point counts are invalid. Input files are capped at 64 MiB and read through a bounded stream.

Use the local preview and ledger for dry runs. Retain evidence for the review interval only, purge it on withdrawal, and remove contact information from any out-of-band requests. Preserve the consent history and withdrawal digest under reviewer control. Pin the trusted ledger head and signed index outside the workspace. The script enforces neither a deletion timer nor remote revocation.
