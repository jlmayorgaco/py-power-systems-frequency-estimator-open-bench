# Release rehearsal runbook

The default release workflow is a **rehearsal only**. It builds and verifies
sdist/wheel artifacts, stores them as temporary GitHub Actions artifacts for
seven days, and prepares local notes/SBOM metadata. It does not create tags,
publish a GitHub Release, deploy, or sign artifacts. A published release needs
separate authorization from the repository owner.

Inspect the [Release package rehearsal](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/main/.github/workflows/release.yml) before running it.

Use the [signed 0.4.0 downloads](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/releases/tag/v0.4.0)
for the current release. A version string or a successful build cannot establish
publication. Record the exact commit for any development build.

The release CLI exports package inputs directly from the supplied full Git commit.
Local edits and untracked package files stay out of the archives. Run the
rehearsal from a clone with the target commit available.

## 1. Check the current version

The package version is dynamic and owned by `src/openfreqbench/_version.py`.
The bump helper works only on development versions and preserves `.dev0`.
On a checkout with an `X.Y.Z` version use `check-tag` below. When preparing a new development
cycle, start from the approved next development version before using `bump`.

```powershell
.venv-ofb/Scripts/python.exe scripts/release_version.py bump --bump patch --dry-run
```

Applying a bump changes the version file, so get separate release authorization
before running this command:

```powershell
bash scripts/version_bump.sh --bump patch
```

For a manual tag string check, supply the version of the stable checkout.
The following example applies to the published 0.4.0 checkout. Skip this
step for a development version. The command only compares version strings.

```powershell
.venv-ofb/Scripts/python.exe scripts/release_version.py check-tag v0.4.0
```

## 2. Run the offline release tests

These checks use temporary local fixtures. They do not need Git history,
Docker, a package index, GitHub credentials, or a pre-existing release file.

```powershell
.venv-ofb/Scripts/python.exe -m pytest `
  tests/unit/test_release_version.py `
  tests/unit/test_package_provenance.py `
  tests/unit/test_release_build.py `
  tests/unit/test_release_verify.py `
  tests/unit/test_release_changelog.py `
  tests/unit/test_release_notes.py `
  tests/unit/test_release_sbom.py `
  tests/unit/test_release_draft.py `
  tests/unit/test_release_workflow.py `
  tests/unit/test_pages_opt_in.py `
  tests/unit/test_sign_tag.py `
  tests/unit/test_verify_signed_tag.py `
  tests/integration/test_installed_wheel.py -q
$scripts = (Get-ChildItem scripts/release*.py).FullName
$tests = (Get-ChildItem tests/unit/test_release*.py).FullName
.venv-ofb/Scripts/python.exe -m ruff check @scripts @tests
.venv-ofb/Scripts/python.exe -m mypy --explicit-package-bases --ignore-missing-imports @scripts
```

## 3. Build and inspect local artifacts

With build tools already installed, produce both formats without build isolation:

```powershell
$revision = git rev-parse HEAD
.venv-ofb/Scripts/python.exe scripts/release_build.py --git-sha $revision --output dist
$version = .venv-ofb/Scripts/python.exe -c "from openfreqbench import __version__; print(__version__)"
.venv-ofb/Scripts/python.exe scripts/release_verify.py dist --expected-version $version --git-sha $revision --manifest dist/release-artifacts.json
```

`release_verify.py` checks wheel/sdist metadata and pure-Python wheel tags,
computes SHA-256 digests, and writes `release-artifacts.json`. Install the wheel
into an isolated target and confirm the installed package version before
reviewing the artifact. CI also installs the exact Python 3.12 release wheel
in a clean virtual environment outside the checkout. It checks dependencies,
runs the two-trial example, verifies the study and renders a second report
with a 50 ms window. Both HTML reports must exist before upload.

```powershell
$wheel = (Get-ChildItem dist/*.whl | Select-Object -First 1).FullName
.venv-ofb/Scripts/python.exe -m pip install --no-deps --target dist/installed $wheel
$env:PYTHONPATH = (Resolve-Path dist/installed).Path
.venv-ofb/Scripts/python.exe -c "import openfreqbench; print(openfreqbench.__version__)"
Remove-Item Env:PYTHONPATH
```

The rehearsal workflow repeats package builds and installation checks on
Python 3.10 through 3.13. The official build stages only the package sources
and packaging inputs. It reads the version and embeds the supplied commit
in both distributions. Always start from a clean, reviewed checkout. CI
checks the embedded data in both archives and records the Git SHA in the
external manifest. A rehearsal uploads temporary Actions artifacts.

### Check the new commands outside the checkout

Install the wheel and the source distribution in separate fresh environments.
For each, copy the two [offset control](../reference.md) CSVs into an empty
working directory. Run the following commands there using the installed CLI.

```sh
ofb version
ofb reference phase.csv frequency.csv --nominal-hz 50 --report-rate-hz 50 --reference-rate-hz 50 --kind simulated --phase-source linear-phase --reference-source offset-control --time-base shared-trigger --uncertainty-mhz 0
ofb matrix plan
ofb matrix run --method Baseline_Passthrough --method PI_GRU --scenario G1_E2_Gaussian_Noise --scenario G4_E18_Chamorro_Event -o coverage
ofb matrix verify coverage
```

Check that `ofb version` matches the version in `release-artifacts.json`.
Expect one interpolated pair and a bias of −10 mHz for
each phase method. The full plan has 1,120 cells. With no playback file or
weights, the four-cell run must preserve one score, one unavailable method and
two case errors. Check the counts in `coverage/manifest.json`. Rehearse the
full matrix separately with the simulated CSV, PyTorch and the approved PI-GRU
weights. Record missing resources, failed cells and common sample counts.

## 4. Prepare review drafts

Generate a local CycloneDX SBOM from wheel metadata. It contains package names
and declared dependencies, with no host, path, user, or Git environment
inventory:

```powershell
.venv-ofb/Scripts/python.exe scripts/release_sbom.py --wheel $wheel --output dist/openfreqbench.cdx.json
```

Render notes from the reviewed changelog and explicitly supplied contributors.
The workflow collects distinct GitHub handles from commits in the release
range. Review contributors whose commits have no linked account.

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

On the `main` branch, the workflow runs automatically.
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
`OFB_ENABLE_SIGNING=true`. Review the tag signing procedure below, then
dispatch the workflow on `main` with the existing `vX.Y.Z` tag and the
successful tag rehearsal run ID. Run it within seven days of the rehearsal.

The job verifies the repository, workflow, tag target and commit. It selects
the Python 3.12 rehearsal's universal wheel and source archive. The offline
gate checks the exact files, checksums, metadata and notes. Only then can
the workflow create an unpublished GitHub draft. It verifies the annotated tag, signs the checksum list with Cosign and verifies that signature. If the assets
expire or disagree with the tag, stop and review the tagged build. Check the
contributors and breaking changes in the draft before any publication.

## Signing sequence

Protect both the `release-signing` and `release-draft` environments with
reviewers. Require a clean, approved stable version on `main` with passing
checks. Signing publishes a record to the Sigstore transparency log.
Only enable these jobs after approval. Rehearsals remain unsigned.

1. Dispatch `sign-tag.yml` on `main` with the stable tag and reviewed SHA.
   Download `signed-tag-object` within one day. Verify the GitHub Actions
   identity with `python scripts/verify_signed_tag.py tag.object --tag vX.Y.Z --sha FULL_SHA`.
2. With separate tag approval, repeat with `--install` to create only the
   local reference. An authorized maintainer pushes just the verified tag
   to trigger a fresh tag build, with the repository version still matching.
3. Check the tag build, including its dependency audit. Dispatch
   [Pages on main](pages.md#archive-the-next-signed-guide) and verify the
   root and each versioned guide. Keep the signed downloads pointing to the
   last public release during review.
4. Dispatch `draft.yml`
   using its run ID while `main` still points to the same SHA. It checks
   the tag, both archive payloads, the notes, the exact file set and hashes.
   It stores `SHA256SUMS.sigstore.json` next to the checksums in the draft.
5. Verify both signing identities and the hashes using the commands in the
   repository README, substituting the candidate tag and files. Check the
   draft before authorizing public distribution. Disable the opt-in variables
   after the approved operation. Once published, verify the public downloads
   without credentials and repeat the installation checks. Update the stable
   links, citation date and changelog status using the actual publication date.
