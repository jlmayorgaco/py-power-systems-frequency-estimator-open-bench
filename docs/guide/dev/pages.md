# Documentation site deployment

The guide is built with MkDocs Material. CI runs `mkdocs build --strict` and uploads the resulting site as a `documentation` artifact, including on pull requests. Download that artifact to preview a proposed documentation change without publishing it.

The GitHub Pages workflow is opt-in and disabled by default. A repository administrator must set the repository variable `OFB_ENABLE_PAGES` to the exact string `true`. Only after that change will pushes to `main` and tags matching `v*` build and deploy the site. Pull requests do not trigger deployment. The workflow grants `contents: read` globally. Only the deployment job has `actions: read`, `pages: write` and `id-token: write`. Each attempt uploads an artifact with a distinct name. Deployment waits until the artifact ID and name appear together in the run.

The public root follows the latest deployment. The `v0.2.0/` directory comes from a separate checkout of the signed tag at commit `c2fb7a7`. The job checks the full revision, builds that guide with its own canonical URL and verifies published bytes after deployment. Every deployment checks the annotated v0.3.0 tag target against commit `e5ae332` and rebuilds the versioned guide at `v0.3.0/`. The latest web layout uses local static font weights for consistent rendering in WebKit. Archived pages keep the styles of their tagged source.

Each deployed page displays its build identifier near the end of the page. Versioned builds use the pushed tag and require an exact match with `__version__` in `src/openfreqbench/_version.py`. A `main` build uses `main-` plus the short commit SHA. Relative CSS and JavaScript URLs receive a matching `v` query parameter. Existing query parameters and fragments are retained, and absolute URLs remain unchanged. Repeating the stamp replaces the previous identifier and cache key.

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
