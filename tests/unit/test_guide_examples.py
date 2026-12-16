"""Execute the public developer examples against the checkout without network access."""

from pathlib import Path
import re

import pytest


@pytest.mark.parametrize("name", ["scenarios", "estimators"])
def test_guide_examples(name):
    path = Path(__file__).parents[2] / "docs" / "guide" / "dev" / f"{name}.md"
    blocks = re.findall(r"```python\n(.*?)\n```", path.read_text(encoding="utf8"), re.S)
    assert blocks
    for block in blocks:
        exec(compile(block, str(path), "exec"), {})
