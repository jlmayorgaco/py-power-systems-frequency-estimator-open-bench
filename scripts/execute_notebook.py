"""Execute the public analysis against a verified demo export and check plot output."""

from __future__ import annotations

import argparse
import base64
import hashlib
import os
from pathlib import Path
import time

from nbconvert.preprocessors import ExecutePreprocessor
import nbformat


def execute(source: Path, output: Path, tables: Path) -> None:
    notebook = nbformat.read(source, as_version=4)
    os.environ["OFB_TABLES"] = str(tables.resolve(strict=True))
    start = time.perf_counter()
    executor = ExecutePreprocessor(
        timeout=25,
        kernel_name="python3",
        record_timing=False,
    )
    executor.preprocess(notebook, {"metadata": {"path": str(Path.cwd())}})
    seconds = time.perf_counter() - start
    if seconds >= 30:
        raise TimeoutError("Notebook exceeded 30 seconds")
    cells = [c for c in notebook.cells if c.cell_type == "code"]
    if not cells or not all(c.outputs for c in cells):
        raise ValueError("Expected outputs from every code cell")
    images = [
        item.data["image/png"]
        for cell in cells
        for item in cell.outputs
        if "image/png" in item.get("data", {})
    ]
    if len(images) != 1:
        raise ValueError("Expected exactly one paired plot")
    image = base64.b64decode(images[0])
    output.parent.mkdir(parents=True, exist_ok=True)
    nbformat.write(notebook, output)
    output.with_suffix(".png").write_bytes(image)
    print(
        f"{len(cells)} cells in {seconds:.2f}s | SHA-256 {hashlib.sha256(image).hexdigest()}",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--tables", type=Path, required=True)
    args = parser.parse_args()
    execute(Path("docs/notebooks/analysis.ipynb"), args.output, args.tables)
