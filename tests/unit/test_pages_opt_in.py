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


def test_pages_workflow_is_opt_in_and_limited_to_main() -> None:
    workflow = _read_yaml(ROOT / ".github/workflows/pages.yml")
    trigger = workflow["on"]
    assert isinstance(trigger, dict)
    push = trigger["push"]
    assert isinstance(push, dict)
    assert set(trigger) == {"push", "workflow_dispatch"}
    assert push == {"branches": ["main"]}
    assert not trigger["workflow_dispatch"]

    jobs = workflow["jobs"]
    assert isinstance(jobs, dict)
    job = jobs["pages"]
    assert isinstance(job, dict)
    assert job["if"] == (
        "vars.OFB_ENABLE_PAGES == 'true' && github.ref == 'refs/heads/main'"
    )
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
    assert ".expired == false and .size_in_bytes > 0" in commands
    assert 'if [[ "$visible" = 1 ]]' in commands
    assert "git rev-parse HEAD" in commands
    assert "c2fb7a7d6f49ed245367453416b01996f50532a9" in commands
    assert "--ref-type tag --ref-name v0.2.0" in commands
    assert "build/site/v0.2.0" in commands
    assert "build/site/v0.3.0" in commands
    assert "--ref-type tag --ref-name v0.3.0" in commands
    assert "refs/tags/v0.3.0^{}" in commands
    assert "e5ae332663589e83259305c4d2da462203463edf" in commands


def test_pages_verifies_the_signed_archive_before_loading_tagged_code() -> None:
    workflow = _read_yaml(ROOT / ".github/workflows/pages.yml")
    jobs = workflow["jobs"]
    assert isinstance(jobs, dict)
    steps = jobs["pages"]["steps"]
    assert steps[0]["with"]["fetch-depth"] == "0"
    assert steps[0]["with"]["persist-credentials"] == "false"
    gate = next(step for step in steps if step.get("id") == "candidate")
    commands = gate["run"]
    sequence = [
        "ref=refs/tags/v0.4.0",
        'git ls-remote origin "$ref"',
        'test "$oid" = "600cdf81e50cf249db60715acbf9c42ccb002ce3"',
        'git rev-parse --verify "$ref"',
        'test "$sha" = "2f9736487cec7de15113004efabe31709a927ddf"',
        'git merge-base --is-ancestor "$sha" "$GITHUB_SHA"',
        'git cat-file tag "$ref"',
        "2bc625472a08fea3bb6a57982c7d8b4978d1032251d305ceef3bf2ded0ca4483",
        "sha256sum --check --strict",
        '_validate_tag(Path(sys.argv[1]).read_bytes(), "v0.4.0", sha)',
        'if _version(source) != "0.4.0"',
        '"verify-tag", "v0.4.0", "--certificate-identity", IDENTITY',
        '"--certificate-oidc-issuer", ISSUER], check=True)',
        'git archive "$sha" docs mkdocs.yml src scripts/site_version.py',
        'echo "oid=$oid" >> "$GITHUB_OUTPUT"',
    ]
    positions = [commands.index(needle) for needle in sequence]
    assert positions == sorted(positions)
    assert "--install" not in commands
    build = next(step for step in steps if "v0.4.0/" in step.get("run", ""))
    assert build["if"] == "steps.candidate.outputs.oid != ''"
    assert build["working-directory"] == "build/candidate"
    assert "--ref-type tag --ref-name v0.4.0" in build["run"]
    deploy = next(i for i, step in enumerate(steps) if step.get("id") == "deployment")
    assert steps.index(gate) < steps.index(build) < deploy
    check, verify = steps[deploy - 1], steps[deploy + 1]
    assert check["env"]["VERIFIED_TAG"] == "${{ steps.candidate.outputs.oid }}"
    assert check["env"]["VERIFIED_TAG"] == verify["env"]["VERIFIED_TAG"]
    assert 'test "$current_tag" = "$VERIFIED_TAG"' in check["run"]
    assert 'if [[ -n "$VERIFIED_TAG" ]]' in verify["run"]
    for version in ("0.2.0", "0.3.0", "0.4.0"):
        assert f'/v{version}/" build/site/v{version}' in verify["run"]


def test_candidate_050_requires_verified_tag_and_preserves_archives() -> None:
    workflow = _read_yaml(ROOT / ".github/workflows/pages.yml")
    steps = workflow["jobs"]["pages"]["steps"]
    gate = next(step for step in steps if step.get("id") == "next_guide")
    run = gate["run"]
    checks = [
        "ref=refs/tags/v0.5.0",
        'git ls-remote origin "$ref"',
        'git show-ref --verify --quiet "$ref"',
        'git rev-parse --verify "$ref"',
        "from scripts.pages_guide import select_guide",
        "pinned_oid=sys.argv[6]",
        "pinned_commit=sys.argv[7]",
        'git cat-file tag "$ref"',
        '_validate_tag(Path(sys.argv[1]).read_bytes(), "v0.5.0", sha)',
        'if _version(source) != "0.5.0"',
        '"verify-tag", "v0.5.0", "--certificate-identity", IDENTITY',
        '"--certificate-oidc-issuer", ISSUER], check=True)',
        'git archive "$sha" docs mkdocs.yml src scripts/site_version.py',
    ]
    order = [run.index(check) for check in checks]
    assert order == sorted(order)
    build = steps[steps.index(gate) + 1]
    assert build["if"] == "steps.next_guide.outputs.oid != ''"
    assert "--ref-type tag --ref-name v0.5.0" in build["run"]
    deploy = next(i for i, step in enumerate(steps) if step.get("id") == "deployment")
    before, after = steps[deploy - 1], steps[deploy + 1]
    assert gate["env"] == {
        "PINNED_OID": "${{ vars.OFB_PAGES_050_TAG_OID }}",
        "PINNED_COMMIT": "${{ vars.OFB_PAGES_050_COMMIT }}",
    }
    assert 'git merge-base --is-ancestor "$sha" "$GITHUB_SHA"' in run
    assert "ARTIFACT_ID" in steps[deploy - 2]["run"]
    assert (
        "git ls-remote --refs origin refs/heads/main refs/tags/v0.4.0 refs/tags/v0.5.0"
        in before["run"]
    )
    assert 'test "$(oid_for refs/heads/main)" = "$GITHUB_SHA"' in before["run"]
    assert before["env"]["NEXT_GUIDE_TAG"] == after["env"]["NEXT_GUIDE_TAG"]
    assert 'test "$next_tag" = "$NEXT_GUIDE_TAG"' in before["run"]
    assert '/v0.5.0/" build/site/v0.5.0' in after["run"]


def test_050_archive_gate_allows_a_release_and_its_pinned_descendants() -> None:
    from scripts.pages_guide import select_guide

    empty = dict(
        event="push",
        main_sha="1" * 40,
        remote_oid="",
        local_oid="",
        tag_commit="",
    )
    assert select_guide(**empty) == ""
    release, tag = "2" * 40, "3" * 40
    signed = dict(
        event="workflow_dispatch",
        main_sha=release,
        tag_commit=release,
        remote_oid=tag,
        local_oid=tag,
        ancestor=True,
    )
    assert select_guide(**signed) == tag
    pinned = dict(signed, event="push", pinned_oid=tag, pinned_commit=release)
    for sha in (release, "4" * 40, "5" * 40):  # release, documentation, revert commit
        assert select_guide(**dict(pinned, main_sha=sha)) == tag


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"pinned_oid": ""}, "both"),
        ({"pinned_commit": ""}, "both"),
        ({"pinned_oid": "broken"}, "invalid pinned"),
        ({"pinned_commit": "broken"}, "invalid pinned"),
        ({"remote_oid": "", "local_oid": "", "tag_commit": ""}, "missing remotely"),
        ({"remote_oid": "6" * 40}, "IDs differ"),
        ({"remote_oid": "6" * 40, "local_oid": "6" * 40}, "reviewed pins"),
        ({"tag_commit": "6" * 40}, "reviewed pins"),
        ({"ancestor": False}, "not an ancestor"),
        ({"pinned_oid": "", "pinned_commit": ""}, "require reviewed tag pins"),
    ],
)
def test_050_rejects_untrusted_archive_changes(change, reason):
    from scripts.pages_guide import select_guide

    pinned = dict(
        event="push",
        main_sha="4" * 40,
        remote_oid="3" * 40,
        local_oid="3" * 40,
        tag_commit="2" * 40,
        pinned_commit="2" * 40,
        pinned_oid="3" * 40,
        ancestor=True,
    )
    with pytest.raises(ValueError, match=reason):
        select_guide(**(pinned | change))


@pytest.mark.parametrize(
    ("event", "local"),
    [("workflow_dispatch", ""), ("push", "3" * 40)],
)
def test_050_missing_tag_requires_a_clean_pre_tag_push(event, local):
    from scripts.pages_guide import select_guide

    with pytest.raises(ValueError, match="only a tag-free pre-tag push"):
        select_guide(
            event=event,
            main_sha="1" * 40,
            remote_oid="",
            local_oid=local,
            tag_commit="",
        )


def test_pages_docs_explain_pr_preview_and_opt_in_gate() -> None:
    docs = (ROOT / "docs/guide/dev/pages.md").read_text(encoding="utf-8")
    assert "documentation` artifact" in docs
    assert "OFB_ENABLE_PAGES" in docs
    assert "Pull requests do not trigger deployment" in docs

    config = _read_yaml(ROOT / "mkdocs.yml")
    nav = config["nav"]
    assert isinstance(nav, list)
    (developer_docs,) = (
        item["Developer Docs"] for item in nav if "Developer Docs" in item
    )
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
