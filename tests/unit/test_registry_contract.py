"""Verify the documented records without contacting a service."""

import json
from pathlib import Path
import re

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).parents[2] / "docs" / "next"


def test_examples_and_disallowed_transitions():
    schema = json.loads((ROOT / "registry_schema.json").read_text(encoding="utf8"))
    Draft202012Validator.check_schema(schema)
    check = Draft202012Validator(schema, format_checker=FormatChecker())
    md = (ROOT / "registry_api.md").read_text(encoding="utf8")
    private, approved = map(json.loads, re.findall(r"```json\n(.*?)\n```", md, re.S))
    check.validate(private)
    check.validate(approved)
    for record in [
        dict(approved, previous="private"),
        dict(private, state="approved"),
        dict(private, previous="withdrawn"),
        dict(approved, review={}),
        dict(private, source="unknown"),
        dict(private, study=dict(private["study"], trials=0)),
    ]:
        assert not check.is_valid(record)
    assert "16 KiB" in md and "24 hours" in md
