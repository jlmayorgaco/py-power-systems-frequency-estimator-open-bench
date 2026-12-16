"""Keep default issue forms usable and the PR review checklist visible."""

from pathlib import Path

import yaml


def test_templates():
    base = Path(__file__).resolve().parents[2] / ".github"
    for name in ("bug_report", "feature_request"):
        form = yaml.safe_load(
            (base / "ISSUE_TEMPLATE" / f"{name}.yml").read_text(encoding="utf-8"),
        )
        assert form["name"] and form["description"]
        fields = [row for row in form["body"] if row["type"] != "markdown"]
        ids = {field["id"] for field in fields}
        assert len(ids) == len(fields) > 0
        assert all(field["attributes"]["label"] for field in fields)
        assert any(field.get("validations", {}).get("required") for field in fields)
    pr = (base / "PULL_REQUEST_TEMPLATE.md").read_text(encoding="utf-8").lower()
    for keyword in ("tests", "documentation", "lint"):
        assert f"- [ ] {keyword}" in pr
