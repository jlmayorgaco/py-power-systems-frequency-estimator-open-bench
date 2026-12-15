"""Logging stays away from machine-readable standard output."""

from __future__ import annotations

import logging
import sys

from rich.logging import RichHandler

from openfreqbench.utils.logger import get_logger


def test_ci_plain_and_env_override(monkeypatch, caplog, capsys):
    monkeypatch.setenv("CI", "true")
    monkeypatch.setenv("PYOPENFREQBENCH_LOGLEVEL", "debug")
    log = get_logger("ofb.ci.control")
    assert not isinstance(log.handlers[0], RichHandler)
    assert log is get_logger("ofb.ci.control")
    log.debug("sample")
    assert caplog.messages == ["sample"]
    out, err = capsys.readouterr()
    assert not out
    assert err == "DEBUG ofb.ci.control sample\n"
    assert get_logger(log.name, logging.ERROR).level == logging.ERROR


def test_interactive_rich_and_unknown_level(monkeypatch):
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setenv("PYOPENFREQBENCH_LOGLEVEL", "other")
    monkeypatch.setattr(sys.stderr, "isatty", lambda: True)
    log = get_logger("ofb.tty.control")
    assert isinstance(log.handlers[0], RichHandler)
    assert log.level == logging.INFO
