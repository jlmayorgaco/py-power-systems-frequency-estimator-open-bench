"""Logging configuration for interactive runs and CI."""

from __future__ import annotations

import logging
import os
import sys

from rich.console import Console
from rich.logging import RichHandler

console = Console(stderr=True)


def get_logger(name: str = "openfreqbench", level: int | None = None) -> logging.Logger:
    """Use an explicit level or PYOPENFREQBENCH_LOGLEVEL, defaulting to INFO."""
    log = logging.getLogger(name)
    requested = os.getenv("PYOPENFREQBENCH_LOGLEVEL", "INFO").strip().upper()
    resolved = logging.getLevelName(requested)
    log.setLevel(
        (
            level
            if level is not None
            else resolved if isinstance(resolved, int) else logging.INFO
        ),
    )
    if not log.handlers:
        handler: logging.Handler
        if sys.stderr.isatty() and not os.getenv("CI"):
            handler = RichHandler(console=console, show_path=False, markup=False)
            handler.setFormatter(logging.Formatter("%(message)s"))
        else:
            handler = logging.StreamHandler(sys.stderr)
            handler.setFormatter(
                logging.Formatter("%(levelname)s %(name)s %(message)s"),
            )
        log.addHandler(handler)
    return log


logger = get_logger()
