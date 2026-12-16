"""Protect the direction of imports for the first clean-architecture slice."""

import ast
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    ("relative", "allowed"),
    [
        (
            "application/paired.py",
            {
                "copy",
                "contextlib",  # Abstract timing port, no clock or profiling implementation.
                "openfreqbench.application.protocol",
                "openfreqbench.metrics.event_windows",
            },
        ),
        (
            "application/protocol.py",
            {
                "openfreqbench.application.paired",
                "openfreqbench.metrics.event_windows",
            },
        ),
        ("metrics/event_windows.py", set()),
    ],
)
def test_inner_modules_keep_io_and_concrete_adapters_out(relative, allowed):
    source = Path(__file__).resolve().parents[3] / "src" / "openfreqbench" / relative
    tree = ast.parse(source.read_text(encoding="utf-8"))
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.module == "contextlib":
                assert {member.name for member in node.names} == {
                    "AbstractContextManager",
                }
            modules.add("." * node.level + (node.module or ""))
        elif isinstance(node, ast.Import):
            assert all(a.name != "contextlib" for a in node.names)
            modules.update(a.name for a in node.names)
    common = {
        "__future__",
        "collections.abc",
        "dataclasses",
        "hashlib",
        "math",
        "numpy",
        "numpy.typing",
        "typing",
    }
    assert (
        modules <= allowed | common
    ), f"Unexpected dependency in {relative}: {modules - allowed - common}"
