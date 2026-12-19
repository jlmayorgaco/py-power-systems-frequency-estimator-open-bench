# Documentation site deployment

The guide is built with MkDocs Material. CI runs `mkdocs build --strict` and uploads the resulting site as a `documentation` artifact, including on pull requests. Download that artifact to preview a proposed documentation change without publishing it.

The GitHub Pages workflow is opt-in and disabled by default. A repository administrator must set `OFB_ENABLE_PAGES` to the exact string `true`. The site deploys on pushes to `main` and on manual dispatch from `main`. Pull requests do not trigger deployment. Pushing a version tag starts a package rehearsal and leaves Pages unchanged. This keeps the root build identifier consistent when the release and branch share a commit.

The workflow grants `contents: read` globally. Only the deployment job has `actions: read`, `pages: write` and `id-token: write`. Each attempt uploads an artifact with a distinct name. The job checks that the branch and candidate tag still match the build. It waits for two consecutive API responses with the expected artifact ID, name, positive size and unexpired status.

The public root follows the latest deployment. The `v0.2.0/` directory comes from a separate checkout of the signed tag at commit `c2fb7a7`. The job checks the full revision, builds that guide with its own canonical URL and verifies published bytes after deployment. Every deployment checks the annotated v0.3.0 tag target against commit `e5ae332` and rebuilds the versioned guide at `v0.3.0/`. The latest web layout uses local static font weights for consistent rendering in WebKit. Archived pages keep the styles of their tagged source.

## Archive the next signed guide

The [0.4.0 archive](https://jlmayorgaco.github.io/py-power-systems-frequency-estimator-open-bench/v0.4.0/) is built from commit `2f9736487cec7de15113004efabe31709a927ddf`. The workflow checks the signed tag object and commit on every push to `main` and on manual deployments. A missing or changed tag stops deployment.

The job matches the remote tag object to the fetched object and requires its target to be an ancestor of `main` or the same commit. The verifier from `main` checks the annotated tag, package version, signing workflow identity and OIDC issuer before the build can run code from the tag. A failed check stops deployment. Keep the tag protected. Pin each subsequent archive to its reviewed tag object and commit before promoting the public links.

The archived guide preserves the source as it stood when signed. Its download links can refer to a previous version. Use [the current installation guide](../getting-started.md) for the published packages. Inspect the root and all three archives before publishing a new release. An archived guide identifies a source revision. The [release procedure](release.md) separately requires review of the signed checksums, downloads and approval for distribution.

## Verify a deployment

Each deployed page displays its build identifier near the end of the page. Versioned builds use the archived tag and require an exact match with `__version__` in `src/openfreqbench/_version.py`. A `main` build uses `main-` plus the short commit SHA. Relative CSS and JavaScript URLs receive a matching `v` query parameter. Existing query parameters and fragments are retained, and absolute URLs remain unchanged. Repeating the stamp replaces the previous identifier and cache key.

After deployment the workflow downloads the landing page, Getting Started and the versioned CSS and JavaScript linked from the landing page. It compares each response with the corresponding local file and retries stale copies for up to six attempts. A successful deployment check requires matching bytes.

The homepage reads a fixed extract of the two-trial Python study. To regenerate the interactive figure and all six mean RMSE values, follow the [local experiment](../getting-started.md) and run `python -m scripts.build_guide_trace first` from the source checkout. The first trace covers −40 to +100 ms at 10 kHz. The chart displays 1,401 observations rounded to five decimal places. Window means use the full stored scores. The offline figure remains available without scripting. Manrope is bundled under the [SIL Open Font License](../assets/manrope-license.txt).

To validate locally, run the following from the repository root.

```console
python -m pip install -r docs/requirements.txt
python -m mkdocs build --strict
python scripts/site_version.py --site-dir build/site --ref-type branch --ref-name main --sha 0123456789abcdef0123456789abcdef01234567
```

The command uses a sample commit SHA for a local preview. The workflow reads the ref and SHA from GitHub's environment. A tag such as `v0.2.0` is accepted only when the package version is `0.2.0`.

This local build does not publish. No workflow activation or repository Pages setting is changed by this documentation.
