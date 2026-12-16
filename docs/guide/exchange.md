# Prepare a study submission for review

The local submission contains a small claim about a verified synthetic IBR study. The private bundle stays on your machine. No command in this workflow uploads files or opens a connection.

## Preview and export

Create a study and its private bundle in new directories using OpenFreqBench 0.3.0 or later. Version 0.2.0 provides only the preview.

```sh
ofb study run --engine python --runs 2 --workers 1 -o study-example
ofb study bundle study-example -o private-bundle
ofb study verify-bundle private-bundle
ofb publish private-bundle --dry-run
ofb publish private-bundle --dry-run --export submission.json
ofb publish private-bundle --dry-run --verify submission.json
```

Export is opt-in and requires a new file outside the bundle. Existing files are never overwritten. Verification checks the private bundle and compares its derived claim with the supplied JSON. The preview makes no file changes.

## Submission format

`ofb-study-submission-v1` contains `schema`, `study`, `evidence_sha256` and `content_sha256`. The study contains only `plan_sha256`, `scenario` and `trials`. The evidence digest covers the canonical bundle file-hash inventory. The content digest covers the other three top-level fields. Canonical serialization uses sorted JSON keys, compact separators, UTF-8 and a final newline. Unknown keys, duplicate keys, invalid counts and digest mismatches are rejected.

The claim excludes raw observations, seeds, paths, free text and machine details. Hashes can link identical evidence across submissions. Review the file before sharing it.

## Contribute a reviewed claim

Inspect `submission.json` and verify it against the original local bundle. If you choose to contribute, open a GitHub issue or pull request for maintainer review and attach only the reviewed claim and a concise description of the study. Follow the repository's contribution guidance. Keep the private bundle and any recordings out of the contribution.

A maintainer with authorized access to the matching bundle can run the verification command above. A claim alone cannot establish that the underlying evidence exists. Checksums detect content changes and bind the claim to an inventory. Scientific validity, independent reproduction and permission to share remain matters for review.
