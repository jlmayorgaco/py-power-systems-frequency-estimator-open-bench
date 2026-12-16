from __future__ import annotations

from pathlib import Path

import pytest
from scripts.site_version import package_version, resolve_version, stamp_site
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
        "actions": "read",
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
    assert any(
        action.startswith("actions/upload-pages-artifact@") for action in actions
    )
    assert any(action.startswith("actions/deploy-pages@") for action in actions)
    commands = "\n".join(str(step.get("run", "")) for step in steps)
    assert "mkdocs build --strict" in commands
    assert "python scripts/site_version.py --site-dir build/site" in commands
    assert "pull_request_target" not in workflow
    upload = next(step for step in steps if step.get("id") == "upload")
    deploy = next(step for step in steps if step.get("id") == "deployment")
    assert upload["with"]["name"] == deploy["with"]["artifact_name"]
    assert "github.run_attempt" in upload["with"]["name"]
    assert "ARTIFACT_ID" in commands and "GITHUB_RUN_ATTEMPT" in commands
    assert "git rev-parse HEAD" in commands
    assert "--ref-type tag --ref-name v0.2.0" in commands
    assert "build/site/v0.2.0" in commands
    assert "build/site/v0.3.0" in commands
    assert "--ref-type tag --ref-name v0.3.0" in commands
    assert "refs/tags/v0.3.0^{}" in commands
    assert "e5ae332663589e83259305c4d2da462203463edf" in commands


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


def test_versions_require_a_safe_matching_release_tag(tmp_path: Path) -> None:
    version_file = tmp_path / "_version.py"
    version_file.write_text('__version__ = "0.2.0"\n', encoding="utf-8")
    assert package_version(version_file) == "0.2.0"
    sha = "0123456789abcdef" * 2 + "01234567"
    assert resolve_version("branch", "main", sha, "0.2.0.dev0") == "main-0123456"
    assert resolve_version("tag", "v0.2.0", sha, "0.2.0") == "v0.2.0"
    for ref_type, name, commit, version in (
        ("tag", "v0.2.0", sha, "0.2.0.dev0"),
        ("tag", "v0.2.0/evil", sha, "0.2.0"),
        ("branch", "feature", sha, "0.2.0"),
        ("branch", "main", "bad", "0.2.0"),
        ("tag", "v0.2.0", sha, '0.2.0" onclick="x'),
    ):
        with pytest.raises(ValueError):
            resolve_version(ref_type, name, commit, version)


def test_stamp_preserves_absolute_links_and_is_idempotent(tmp_path: Path) -> None:
    index = tmp_path / "index.html"
    index.write_text(
        '<html><body>\r\n<link href="assets/main.css?theme=dark&amp;v=old#frag">'
        '<script src="../assets/app.js"></script>'
        '<a href="https://example.com/a.css">external</a>'
        '<a href="//example.com/a.js">network</a>'
        '<a href="/assets/root.css">root</a><a href="#part">anchor</a>'
        "</body></html>",
        encoding="utf-8",
    )
    assert stamp_site(tmp_path, "main-0123456") == 1
    assert b"\r\n" not in index.read_bytes()
    first = index.read_text(encoding="utf-8")
    assert "assets/main.css?theme=dark&amp;v=main-0123456#frag" in first
    assert "../assets/app.js?v=main-0123456" in first
    assert "https://example.com/a.css" in first
    assert "//example.com/a.js" in first
    assert "/assets/root.css" in first
    assert 'href="#part"' in first
    stamp_site(tmp_path, "main-0123456")
    assert index.read_text(encoding="utf-8") == first
    stamp_site(tmp_path, "v0.2.0")
    updated = index.read_text(encoding="utf-8")
    assert updated.count("Documentation build:") == 1
    assert "v=main-0123456" not in updated
    assert "v=v0.2.0" in updated
    with pytest.raises(ValueError):
        stamp_site(tmp_path, 'v0.2.0" onclick="x')


def test_deployment_matches_entry_points_and_versioned_assets(tmp_path, monkeypatch):
    from io import BytesIO

    from scripts import check_pages

    html = '<body><link href="a.css"><script src="b.js"></script></body>'
    (tmp_path / "index.html").write_text(html, encoding="utf8")
    (tmp_path / "getting-started").mkdir()
    (tmp_path / "getting-started/index.html").write_text(
        "<body>Quickstart</body>",
        encoding="utf8",
    )
    (tmp_path / "a.css").write_bytes(b"body{}")
    (tmp_path / "b.js").write_bytes(b"run()")
    stamp_site(tmp_path, "v0.2.0")
    files = check_pages.expected_files(tmp_path)
    assert set(files) == {"", "getting-started/", "a.css?v=v0.2.0", "b.js?v=v0.2.0"}
    root = "https://example.org/project/"
    observed = []

    class Response(BytesIO):
        status = 200

    def get(url, timeout):
        assert url.startswith(root) and timeout > 0
        observed.append(url)
        return Response(files[url.removeprefix(root)])

    monkeypatch.setattr(check_pages, "urlopen", get)
    check_pages.verify(tmp_path, root)
    assert len(observed) == 4
    files["b.js?v=v0.2.0"] = b"old"
    with pytest.raises(OSError, match="stale"):
        check_pages.verify(tmp_path, root, attempts=1)
    (tmp_path / "index.html").write_text(html, encoding="utf8")
    with pytest.raises(ValueError, match="stamp"):
        check_pages.verify(tmp_path, root, attempts=1)
