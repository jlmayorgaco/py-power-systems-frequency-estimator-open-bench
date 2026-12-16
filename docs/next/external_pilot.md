# External replication protocol

The pilot coordinator invites a researcher only after explicit consent. Agree on the study, allowed data, retention period, withdrawal contact and intended audience. Record consent privately. The default is local use of a synthetic bundle. Do not send captures, credentials, personal paths or estimator source. A withdrawal stops further sharing. No participant data belongs in Git.

## Preparation by the study owner

Freeze the commit, recipe, library hash, seeds, tolerances, protocol, coverage rule and intended results before the replication. Copy the package with `ofb study bundle artifacts/first -o private-copy`. Record the SHA-256 of `bundle.json` separately and provide it over a trusted channel. Record the declared RMSE values and counts from the original `windows.csv`. The owner signs off only when all cases are present and synthetic.

## Offline checks by the replicator

Start in an isolated virtual environment. Use a previously prepared wheelhouse that contains the recorded version and all dependencies. Run the following locally with networking disabled.

```bash
python -m pip install --no-index --find-links wheelhouse openfreqbench
ofb version
python -c "import hashlib,pathlib; print(hashlib.sha256(pathlib.Path('private-copy/bundle.json').read_bytes()).hexdigest())"
ofb study verify-bundle private-copy
ofb study report private-copy -o replicated
ofb study export private-copy --ieee -o figures
```

Check the independently recorded digest before opening the bundle. Compare installed OpenFreqBench, Python and NumPy versions to `bundle.json`. A version mismatch blocks a successful replication. A fresh engine run also requires the original implementation and compiler settings. Report re-scoring as re-scoring, separate from independent signal generation.

The replicator matches every row by scenario, seed, signal SHA-256, method and window. Require the same counts, masks, statuses and units. Compare each finite RMSE and peak against the frozen values using the declared tolerance. Missing values must remain missing. Check every declared pair, including failures. Any discrepancy or unverified version blocks acceptance until owner review.

## Optional method integration

The researcher receives `ofb study inputs private-copy -o inputs`. Return one local prediction CSV per seed with `signal_sha256,t_s,frequency_hz,valid`. Run `ofb study compare private-copy --predictions predictions --method Candidate-v1 -o comparison`. Review any losses in coverage before interpreting the paired differences. Candidate agreement is not a criterion for successful replication of the original study.

## Review record

| Field | Record |
| --- | --- |
| Study owner and reviewer codes | |
| Consent scope and retention deadline | |
| Start, finish and elapsed time | |
| Commit, versions and bundle SHA-256 | |
| Expected and observed rows, masks and hash differences | |
| Largest numerical discrepancy, units and tolerance | |
| Excluded seeds and cause | |
| Decision by coordinator | pending / blocked / reproduced |
| Corrective action and retest date | |

This document defines the protocol. It records no external participation or endorsement.
