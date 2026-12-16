# Documentation site deployment

The guide is built with MkDocs Material. CI runs `mkdocs build --strict` and uploads the resulting site as a `documentation` artifact, including on pull requests. Download that artifact to preview a proposed documentation change without publishing it.

The GitHub Pages workflow is opt-in and disabled by default. A repository administrator must set the repository variable `OFB_ENABLE_PAGES` to the exact string `true`. Only after that change will pushes to `main` and tags matching `v*` build and deploy the site. Pull requests do not trigger deployment. The workflow grants `contents: read` globally and `pages: write` plus `id-token: write` only to the deployment job, using GitHub's Pages artifact and deploy actions.

Each deployed page displays its build identifier in the footer. Versioned builds use the pushed tag; `main` builds use `main-` plus the short commit SHA. Local CSS and JavaScript URLs receive a matching `?v=` key so browsers fetch assets after a new build.

To validate locally:

```console
python -m pip install -r docs/requirements.txt
python -m mkdocs build --strict
```

This local build does not publish. No workflow activation or repository Pages setting is changed by this documentation.
