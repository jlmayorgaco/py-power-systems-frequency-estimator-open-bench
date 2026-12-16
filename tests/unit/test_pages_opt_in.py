from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def _read_yaml(path: Path) -> dict[str, object]:
    with path.open(encoding="utf-8") as stream:
        value = yaml.load(stream, Loader=yaml.BaseLoader)
    assert isinstance(value, dict)
    return value


def test_pages_workflow_is_opt_in_and_limited_to_main_and_version_tags() -> None:
    workflow = _read_yaml(ROOT / ".github/workflows/pages.yml")
    trigger = workflow["on"]
    assert isinstance(trigger, dict)
    push = trigger["push"]
    assert isinstance(push, dict)
    assert push == {"branches": ["main"], "tags": ["v*"]}
    assert "pull_request" not in trigger

    jobs = workflow["jobs"]
    assert isinstance(jobs, dict)
    job = jobs["pages"]
    assert isinstance(job, dict)
    assert job["if"] == "vars.OFB_ENABLE_PAGES == 'true'"
    assert workflow["permissions"] == {"contents": "read"}
    assert job["permissions"] == {
        "contents": "read",
        "pages": "write",
        "id-token": "write",
    }


def test_pages_workflow_builds_versioned_site_and_deploys_only_uploaded_artifact() -> (
    None
):
    workflow = _read_yaml(ROOT / ".github/workflows/pages.yml")
    jobs = workflow["jobs"]
    assert isinstance(jobs, dict)
    job = jobs["pages"]
    assert isinstance(job, dict)
    steps = job["steps"]
    assert isinstance(steps, list)
    actions = [step.get("uses", "") for step in steps]
    assert "actions/upload-pages-artifact@v3" in actions
    assert "actions/deploy-pages@v4" in actions
    commands = "\n".join(str(step.get("run", "")) for step in steps)
    assert "mkdocs build --strict" in commands
    assert "github.ref_name" in str(steps)
    assert "GITHUB_SHA" in commands
    assert "?v=" in commands


def test_pages_docs_explain_pr_preview_and_opt_in_gate() -> None:
    docs = (ROOT / "docs/guide/dev/pages.md").read_text(encoding="utf-8")
    assert "documentation` artifact" in docs
    assert "OFB_ENABLE_PAGES" in docs
    assert "Pull requests do not trigger deployment" in docs

    config = _read_yaml(ROOT / "mkdocs.yml")
    nav = config["nav"]
    assert isinstance(nav, list)
    developer_docs = nav[2]["Developer Docs"]
    assert {"Pages deployment": "dev/pages.md"} in developer_docs
