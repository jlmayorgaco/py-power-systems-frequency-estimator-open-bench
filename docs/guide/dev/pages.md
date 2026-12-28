# Documentation site deployment

The guide is built with MkDocs Material. CI runs `mkdocs build --strict` and uploads the resulting site as a `documentation` artifact, including on pull requests. Download that artifact to preview a proposed documentation change without publishing it.

The GitHub Pages workflow is opt-in and disabled by default. A repository administrator must set `OFB_ENABLE_PAGES` to the exact string `true`. The site deploys on pushes to `main` and on manual dispatch from `main`. Pull requests do not trigger deployment. Pushing a version tag starts a package rehearsal and leaves Pages unchanged. This keeps the root build identifier consistent when the release and branch share a commit.

The workflow grants `contents: read` globally. Only the deployment job has `actions: read`, `pages: write` and `id-token: write`. Each attempt uploads an artifact with a distinct name. The job checks that the branch and candidate tag still match the build. It waits for two consecutive API responses with the expected artifact ID, name, positive size and unexpired status.

The public root follows the latest deployment. The `v0.2.0/` directory comes from a separate checkout of the signed tag at commit `c2fb7a7`. The job checks the full revision, builds that guide with its own canonical URL and verifies published bytes after deployment. Every deployment checks the annotated v0.3.0 tag target against commit `e5ae332` and rebuilds the versioned guide at `v0.3.0/`. The 0.4.0 archive is rebuilt from signed tag object `600cdf8` at commit `2f97364`. The latest web layout uses local static font weights for consistent rendering in WebKit. Archived pages keep the styles of their tagged source.

## Archive the next signed guide

Before the tag exists, a push to `main` builds the root and earlier archives. Manual dispatch requires the signed 0.5.0 tag. A checkout with a missing remote tag, or a single configured pin, fails the check.

1. Dispatch the first archive build from the exact signed release commit. This path works before the two archive identifiers have been configured.
2. After independently verifying the signature, signing identity, issuer, package version and release commit, record both lowercase 40-character IDs. Use `git rev-parse refs/tags/v0.5.0` for the annotated tag object and `git rev-parse 'refs/tags/v0.5.0^{commit}'` for its target.
3. Before advancing `main`, set repository Actions variables `OFB_PAGES_050_TAG_OID` and `OFB_PAGES_050_COMMIT` to those reviewed IDs. Keep both pins in place. Without them a fresh checkout cannot distinguish a deleted remote tag from the period before the first tag.
4. On later builds, the release commit must be an ancestor of `main`. The workflow verifies the signed tag again before extracting the archived tree. After the upload is visible, a single remote snapshot checks that `main` and both the 0.4.0 and 0.5.0 tag references still match the build.
5. Check the current guide at the project root, the lab at `laboratory/` and the archive at `v0.5.0/` under that root. To roll back a documentation change, revert that change on current `main` and build the new descendant. Keep the signed archive and both pins unchanged. Rerunning a stale deployment must fail.

## Check the four researcher paths

A standalone `mkdocs build --strict` uses the phase example and the local Python workflow. Pages uses `mkdocs build --strict --config-file mkdocs.pages.yml` for the voltage laboratory. When the checkout includes the browser editor builder, the same command uses `mkdocs.studio.yml` instead. Run `python -m scripts.check_guide_lab build/site` after assembling the site to confirm the links match the generated files before uploading. A paired-study page alone cannot handle a studio link. Confirm the lab manifest includes `browser_runtime` and the lab navigation exposes Method studio before selecting that mode. The archived guides use their own configuration.

With Playwright and Chromium installed, serve the assembled site under a nested path on localhost. For example, if the site lives in `build/site`, run `python -m http.server 8000 --bind 127.0.0.1 --directory build`. In a second terminal, run `node scripts/check_guide_journeys.cjs http://127.0.0.1:8000/site/ quick`. Replace `quick` with `phase` or `studio` for the corresponding build. The check follows keyboard focus at desktop and phone widths, opens the four destinations and checks the coverage CSV.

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
