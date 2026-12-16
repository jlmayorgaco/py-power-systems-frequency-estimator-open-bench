"""Create single source files or standalone, executable starter projects."""

from __future__ import annotations

import json
import keyword
from pathlib import Path
import re
from typing import Annotated

from jinja2 import Environment, FileSystemLoader, StrictUndefined
import typer

_TEMPLATES = {
    "estimator": ("estimator.py.jinja", "src/openfreqbench/estimators/families"),
    "scenario": ("scenario.py.jinja", "src/openfreqbench/scenarios/g2"),
    "config": ("config.yaml.jinja", "examples"),
}


def scaffold_cmd(
    kind: Annotated[str, typer.Argument(help="estimator, scenario or config")],
    name: Annotated[str, typer.Argument(help="Python class name such as GridTracker")],
    output_dir: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Destination directory."),
    ] = None,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Preview without writing."),
    ] = False,
    project: Annotated[
        bool,
        typer.Option(
            "--project",
            help="Include configuration, tests and README in a new directory.",
        ),
    ] = False,
) -> None:
    """Create a starter. Existing files are never overwritten."""
    from openfreqbench.io.trace_store import new_directory

    kind = kind.lower()
    if kind not in _TEMPLATES or (project and kind == "config"):
        raise typer.BadParameter(
            "Choose estimator or scenario for projects, or config for a single YAML file",
        )
    if not name.isascii() or not name.isidentifier() or keyword.iskeyword(name):
        raise typer.BadParameter("Expected a Python identifier without paths")
    template, default_out = _TEMPLATES[kind]
    env = Environment(
        loader=FileSystemLoader(Path(__file__).resolve().parents[1] / "templates"),
        undefined=StrictUndefined,
        autoescape=False,
        keep_trailing_newline=True,
    )
    module = _to_snake(name)
    if keyword.iskeyword(module) or module in {
        "json",
        "pytest",
        "openfreqbench",
        "numpy",
        "pathlib",
        "dataclasses",
    }:
        raise typer.BadParameter(
            "Choose a distinct module name that does not shadow an import",
        )
    context = {"class_name": name, "name": name, "module_name": module}
    source = env.get_template(template).render(**context)
    folder = output_dir or Path(module if project else default_out)
    filename = module + (".yaml" if kind == "config" else ".py")
    contents = {filename: source}
    if project:
        config = (
            {"fs_hz": 10000, "window_size": 1000, "nominal_hz": 60}
            if kind == "estimator"
            else {"fs_hz": 10000, "duration_s": 1.0, "seed": 42}
        )
        contents.update(
            {
                "config.json": json.dumps(config, indent=2) + "\n",
                f"test_{module}.py": env.get_template(f"{kind}_test.py.jinja").render(
                    **context,
                ),
                "README.md": f"# {name}\n\nUse the Python environment with OpenFreqBench and pytest installed. "
                f"Run `python -m pytest -q` here. Edit `{filename}` and `config.json` together. "
                "The starter is a working example and carries no benchmark eligibility. "
                "Keep reference values outside the estimator.\n",
            },
        )
    if dry_run:
        for filename, content in contents.items():
            typer.echo(f"{folder/filename}\n{content}")
        return
    try:
        if project:
            with new_directory(folder) as stage:
                for filename, content in contents.items():
                    (stage / filename).write_text(content, encoding="utf-8")
        else:
            folder.mkdir(parents=True, exist_ok=True)
            with (folder / filename).open("x", encoding="utf-8") as stream:
                stream.write(source)
    except OSError as exc:
        typer.echo(f"Cannot create starter: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(str(folder if project else folder / filename))


def _to_snake(name: str) -> str:
    first = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", name)
    return re.sub(r"([a-z\d])([A-Z])", r"\1_\2", first).lower()
