# Share a reproducible experiment

A reviewer can inspect and rescore a synthetic experiment without receiving the estimator. To repeat the predictions, arrange a separate transfer of the trusted source, declared assets and an audited wheelhouse. No server or account is required.

## Author

```bash
ofb doctor --json
ofb new-method tracker.py
ofb lab run tracker.py --trials 1 --license Apache-2.0 -o smoke
ofb lab run tracker.py --trials 60 --seed 41000 -o study
```

Use the license that actually covers your method. The default is `NOASSERTION`. Keep the returned `bundle_sha256` independently of the directory, for example in the lab record. The hash identifies `bundle.json`, which binds the protocol, input hashes, evidence digest, engine components, versions and replay instructions. An unpinned check establishes internal consistency only.

This command runs the five synthetic [research conditions](researcher.md) with two controls. One trial is a smoke check. The separate 16-control panel uses a different protocol. To inspect its local inventory use `ofb doctor --json --dataset CAMPAIGN`. A full inventory has 2,700 recordings and 2,700 sidecars. Counts alone do not verify the data. The diagnostic reports requested thread limits from the environment and logical CPU count. Install the panel extra for Numba or the OpenDSS extra for DSS-Python if the corresponding workflow is unavailable.

Add `--dependency DISTRIBUTION` for each additional installed package. Repeat `--module HELPER` and `--weight FILE` for additional local inputs, in order. These options record byte hashes only. Arrange imports and file access separately. The runner cannot discover undeclared inputs or prove which files the method read. Check the outputs before sharing. The bundle contains synthetic observations, predictions, scores and hashes. It does not copy the submitted Python file, helper paths, weights or private recordings.

## Reviewer

Use a trusted installation in a clean directory. Inspect the receipt before opening exported reports.

```bash
ofb lab verify study --expected-sha256 DIGEST
```

Replace `DIGEST` with the independent value. The command checks the inventory, regenerates synthetic inputs and recomputes scores. It never imports the supplied method. Check `failed_trials`, `environment_differences` and `engine_matches`. A successful review keeps `predictions_reproduced` false.

## Offline replay

On a connected machine prepare a reviewed wheelhouse for the same Python version, operating system and architecture. Use an exact checkout or a trusted matching wheel. Review the dependency file before using it. For a development checkout, build the project wheel first.

```bash
python -m pip wheel --no-deps . -w wheels
python -m pip download --only-binary=:all: --find-links wheels -r study/requirements.lock -d wheels
```

Retain the wheelhouse with its own trusted checksums. The lock pins direct runtime distributions and declared extras. It does not pin every transitive dependency, native library or wheel byte. In a separate, empty virtual environment with the same Python patch version, use only the reviewed wheels.

```bash
python -m pip install --no-index --find-links wheels -r study/requirements.lock
python -m pip check
ofb lab verify study --expected-sha256 DIGEST
ofb lab reproduce study tracker.py --expected-sha256 DIGEST
```

Only run trusted code. The method runs with your account permissions. Repeat the asset flags in their original order. Replay checks the source and environment before execution, then compares every input hash, estimate, unavailable sample and failure label exactly. A changed dependency or a prediction mismatch exits with code 2. Preserved failed trials exit with code 3, including on a matching replay. A successful local replay establishes agreement in that environment. Independent validation still needs a separate investigator and an appropriate reference.
