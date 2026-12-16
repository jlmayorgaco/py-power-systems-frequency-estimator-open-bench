# Release rehearsal runbook

The default release workflow is a **rehearsal only**. It builds and verifies
sdist/wheel artifacts, stores them as temporary GitHub Actions artifacts for
seven days, and prepares local notes/SBOM metadata. It does not create tags,
publish a GitHub Release, deploy, or sign artifacts. A published release needs
separate authorization from the repository owner.

Inspect the [Release package rehearsal](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/codex/openfreqbench-relaunch/.github/workflows/release.yml) before running it.

## 1. Check the current version

The package version is dynamic and owned by `src/openfreqbench/_version.py`.
The bump helper preserves `.dev0` and never edits `pyproject.toml` or
`__init__.py`.

```powershell
.venv-ofb/Scripts/python.exe scripts/release_version.py bump --bump patch --dry-run
```

Applying a bump changes the version file, so get separate release authorization
before running this command:

```powershell
bash scripts/version_bump.sh --bump patch
```

For a manual tag string check, compare the supplied value against the package
version. This command does not inspect or create Git tags:

```powershell
.venv-ofb/Scripts/python.exe scripts/release_version.py check-tag v0.2.0.dev0
```

## 2. Run the offline release tests

These checks use temporary local fixtures. They do not need Git history,
Docker, a package index, GitHub credentials, or a pre-existing release file.

```powershell
.venv-ofb/Scripts/python.exe -m pytest `
  tests/unit/test_release_version.py `
  tests/unit/test_release_verify.py `
  tests/unit/test_release_changelog.py `
  tests/unit/test_release_notes.py `
  tests/unit/test_release_sbom.py `
  tests/unit/test_release_draft.py `
  tests/unit/test_release_workflow.py -q
.venv-ofb/Scripts/python.exe -m ruff check scripts/release*.py tests/unit/test_release*.py
.venv-ofb/Scripts/python.exe -m mypy --ignore-missing-imports scripts/release*.py
```

## 3. Build and inspect local artifacts

With build tools already installed, produce both formats without build isolation:

```powershell
.venv-ofb/Scripts/python.exe -m build --no-isolation --sdist --wheel --outdir dist .
$version = .venv-ofb/Scripts/python.exe -c "from openfreqbench import __version__; print(__version__)"
.venv-ofb/Scripts/python.exe scripts/release_verify.py dist --expected-version $version
```

`release_verify.py` checks wheel/sdist metadata and pure-Python wheel tags,
computes SHA-256 digests, and writes `release-artifacts.json`. Install the wheel
into an isolated target and confirm the installed package version before
reviewing the artifact:

```powershell
$wheel = (Get-ChildItem dist/*.whl | Select-Object -First 1).FullName
.venv-ofb/Scripts/python.exe -m pip install --no-deps --target dist/installed $wheel
$env:PYTHONPATH = (Resolve-Path dist/installed).Path
.venv-ofb/Scripts/python.exe -c "import openfreqbench; print(openfreqbench.__version__)"
Remove-Item Env:PYTHONPATH
```

The rehearsal workflow repeats package builds and installation checks on
Python 3.10 through 3.13. It includes the GitHub Actions SHA in its local
artifact manifest and uploads artifacts only to the Actions run, not a Release.

## 4. Prepare review drafts

Generate a local CycloneDX SBOM from wheel metadata. It contains package names
and declared dependencies, with no host, path, user, or Git environment
inventory:

```powershell
.venv-ofb/Scripts/python.exe scripts/release_sbom.py --wheel $wheel --output dist/openfreqbench.cdx.json
```

Render notes from the reviewed changelog and explicitly supplied contributors.
The workflow uses GitHub Actions actor metadata as an initial contributor
entry; review that list because it is not a full contributor roster.

```powershell
$version = .venv-ofb/Scripts/python.exe -c "from openfreqbench import __version__; print(__version__)"
.venv-ofb/Scripts/python.exe scripts/release_notes.py `
  --version $version --changelog CHANGELOG.md --contributor example-user `
  --output dist/release-notes-draft.md
.venv-ofb/Scripts/python.exe scripts/release_draft.py `
  --artifacts dist/release-artifacts.json `
  --notes dist/release-notes-draft.md `
  --sbom dist/openfreqbench.cdx.json `
  --output dist/release-draft.json
```

The draft JSON explicitly records `rehearsal_only_not_published` and
`not_signed`. The changelog generator accepts conventional commit messages
and hashes as input; it does not read Git or overwrite `CHANGELOG.md`.

## 5. Rehearse through GitHub Actions

On the `codex/openfreqbench-relaunch` branch, the workflow runs automatically.
It can also be started manually from the workflow page. The optional
`package_tag` input checks a supplied string against `_version.py` without
creating a tag. The default run generates a verified wheel, sdist, local SBOM,
notes draft, unpublished release-draft JSON, and checksums as short-lived
Actions artifacts.

A version tag or an explicit manual request runs `pip-audit` against
`pyproject.toml`. It contacts public advisory feeds using declared public
package names and versions. The job resolves the public project dependencies in isolation. It runs on version tags and fails for any reported advisory. A local rehearsal on 15 December 2026 checked 31 resolved dependencies and reported no known vulnerabilities. Results depend on package versions and advisory data at the time of the check.

## Decision guide

| Result | Action |
| --- | --- |
| Tag string and package version differ | Stop and correct the proposed version/tag pair after approval. |
| Build or install check fails | Inspect the Python matrix log and fix the package/build issue before another rehearsal. |
| Wheel or sdist metadata differs from `_version.py` | Discard that rehearsal artifact and rebuild after the version source is corrected. |
| A required timing measurement is below clock resolution | Do not compare it as a valid TTE. Rerun with a measurement setup that resolves it. |
| Optional advisory audit reports a vulnerability | Stop release preparation and review the affected dependency and severity. |
| SBOM contains information outside package names and declared dependencies | Do not distribute it. Inspect and regenerate a minimal local SBOM. |
| Notes omit a change or contributor | Edit the draft for review. The generator does not publish it. |

## Rollback and authorization boundary

The workflow creates no tag or Release, so a failed rehearsal has no remote
release state to roll back. Its temporary Actions artifacts expire after seven
days. Keep or remove local `dist/` outputs according to the workspace's normal
artifact handling.

Before an actual release, a separate approval is needed for version promotion,
tag creation, publishing the GitHub Release, deployment, and signing keys.
The current workflow does not request `contents: write`, create a tag, or call
the Releases API. Signing, public distribution of the SBOM, and deployment are
not enabled. Review generated notes, checksums, wheel/sdist contents, and SBOM
before any separately authorized publication step.


## Optional GitHub draft after approval

The separate `draft.yml` workflow is disabled by default. After reviewing
the stable version and the tag, restrict the `release-draft` environment
to reviewed deployments from `main`. Protect tags and require a reviewer.
An authorized maintainer can then enable `OFB_ENABLE_DRAFTS=true` and
dispatch the workflow on `main` with the existing `vX.Y.Z` tag and the
successful tag rehearsal run ID. Run it within seven days of the rehearsal.

The job verifies the repository, workflow, tag target and commit. It selects
the Python 3.12 rehearsal's universal wheel and source archive. The offline
gate checks the exact files, checksums, metadata and notes. Only then can
the workflow create an unpublished GitHub draft. It never creates a tag,
overwrites a release, signs artifacts or publishes packages. If the assets
expire or disagree with the tag, stop and review the tagged build. Check the
contributors and breaking changes in the draft before any publication.

For a separately signed candidate, verify the maintainer's trusted key
fingerprint outside this repository. Use `git verify-tag vX.Y.Z` for a signed
tag and `gpg --verify SHA256SUMS.asc SHA256SUMS` for a detached signature
before checking the hashes from the parent of `dist/` with
`sha256sum -c dist/SHA256SUMS`. The rehearsal produces unsigned checksums.
