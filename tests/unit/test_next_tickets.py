"""The execution queue must be deterministic, explicit and acyclic."""

from dataclasses import replace
from pathlib import Path
import runpy

import pytest

BOARD = runpy.run_path(
    str(Path(__file__).resolve().parents[2] / "scripts/next_tickets.py"),
)
Ticket = BOARD["Ticket"]
validate = BOARD["validate"]
ready = BOARD["ready"]
read_ticket = BOARD["read_ticket"]
FIRST = Ticket("NEXT-001", "A", "P1", "luna_engine", "todo", ())
SECOND = Ticket("NEXT-002", "B", "P0", "luna_engine", "todo", (FIRST.key,))


def test_dependency_must_close_before_priority_matters():
    independent = replace(SECOND, key="NEXT-003", needs=())
    assert ready(validate([SECOND, FIRST, independent])) == [independent, FIRST]
    assert ready(validate([replace(FIRST, status="done"), SECOND])) == [SECOND]
    assert ready(validate([replace(FIRST, status="blocked"), SECOND])) == []


@pytest.mark.parametrize(
    "items",
    [
        [FIRST, FIRST],
        [SECOND],
        [replace(FIRST, needs=(SECOND.key,)), SECOND],
        [FIRST, replace(SECOND, status="done")],
        [FIRST, replace(SECOND, status="doing")],
    ],
)
def test_reject_invalid_graph(items):
    with pytest.raises(ValueError):
        validate(items)


def test_checklist_and_evidence_required_for_closure(tmp_path):
    path = tmp_path / "NEXT-001.md"
    body = """---
id: NEXT-001
status: done
priority: P0
agent: luna_engine
depends_on: []
---
# NEXT-001 Work
## Objetivo
Task
## Alcance
Scope
## Trabajo
1. Work
## Aceptación
- [x] positive
- [x] negative
## Verificación
python -m pytest tests
## Evidencia
2 passed
"""
    path.write_text(body, encoding="utf-8")
    with pytest.raises(ValueError, match="agente"):
        read_ticket(path, set())
    assert read_ticket(path, {"luna_engine"}).status == "done"
    for bad in (body.replace("[x]", "[ ]"), body.replace("2 passed", "Pendiente.")):
        path.write_text(bad, encoding="utf-8")
        with pytest.raises(ValueError, match="cierre"):
            read_ticket(path, {"luna_engine"})


def test_real_index_and_agent_profiles():
    agents = {p.stem for p in (BOARD["ROOT"] / ".codex/agents").glob("luna_*.toml")}
    tickets = validate(
        [read_ticket(p, agents) for p in (BOARD["BOARD"] / "tickets").glob("*.md")],
    )
    index = (BOARD["BOARD"] / "README.md").read_text(encoding="utf-8")
    assert index == BOARD["render"](tickets)
