"""Validate Markdown tickets and derive a work queue. Run from any directory."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
import re

import yaml

ROOT = Path(__file__).resolve().parents[1]
BOARD = ROOT / "docs/next"
SECTIONS = ("Objetivo", "Alcance", "Trabajo", "Aceptación", "Verificación", "Evidencia")
STATES = {
    "todo": "Pendiente",
    "doing": "En curso",
    "done": "Cerrado",
    "blocked": "Bloqueado",
}


@dataclass(frozen=True)
class Ticket:
    key: str
    title: str
    priority: str
    agent: str
    status: str
    needs: tuple[str, ...]


def read_ticket(path: Path, agents: set[str]) -> Ticket:
    raw = path.read_text(encoding="utf-8-sig")
    if not re.fullmatch(r"NEXT-\d{3}", path.stem) or not raw.startswith("---\n"):
        raise ValueError(f"{path.name}: identificador o cabecera inválidos")
    header, sep, body = raw[4:].partition("\n---\n")
    fields = yaml.safe_load(header)
    expected = {"id", "priority", "agent", "status", "depends_on"}
    if not sep or not isinstance(fields, dict) or set(fields) != expected:
        raise ValueError(f"{path.name}: revisar campos de la cabecera")
    key = path.stem
    if fields["id"] != key or fields["agent"] not in agents:
        raise ValueError(f"{key}: ID o agente desconocido")
    status = fields["status"]
    if status not in STATES or fields["priority"] not in {"P0", "P1", "P2"}:
        raise ValueError(f"{key}: estado o prioridad desconocidos")
    needs = fields["depends_on"]
    if not isinstance(needs, list) or not all(isinstance(n, str) for n in needs):
        raise ValueError(f"{key}: depends_on requiere una lista de identificadores")
    if len(needs) != len(set(needs)):
        raise ValueError(f"{key}: dependencia repetida")
    parts = re.split(r"^## (.+)$", body.strip(), flags=re.MULTILINE)
    title = parts[0].strip().removeprefix(f"# {key} ")
    if not title or title == parts[0].strip() or tuple(parts[1::2]) != SECTIONS:
        raise ValueError(f"{key}: título o secciones incorrectas")
    sections = dict(zip(parts[1::2], parts[2::2], strict=True))
    if not all(s.strip() for s in sections.values()):
        raise ValueError(f"{key}: sección vacía")
    criteria = re.findall(r"^- \[([ xX])\] .+", sections["Aceptación"], re.MULTILINE)
    if len(criteria) < 2 or "python -m pytest" not in sections["Verificación"]:
        raise ValueError(f"{key}: faltan criterios o comando de prueba")
    if status == "done" and (
        " " in criteria or sections["Evidencia"].strip().lower().startswith("pendiente")
    ):
        raise ValueError(f"{key}: cierre sin evidencia o criterios pendientes")
    return Ticket(key, title, fields["priority"], fields["agent"], status, tuple(needs))


def validate(tickets: list[Ticket]) -> dict[str, Ticket]:
    by_key = {t.key: t for t in tickets}
    if not tickets or len(by_key) != len(tickets):
        raise ValueError("Tablero vacío o identificador duplicado")
    for t in tickets:
        missing = set(t.needs) - by_key.keys()
        if missing:
            raise ValueError(f"{t.key}: dependencias desconocidas {sorted(missing)}")
    try:
        TopologicalSorter({t.key: t.needs for t in tickets}).prepare()
    except CycleError as error:
        raise ValueError(f"Ciclo de dependencias: {error.args[1]}") from error
    for t in tickets:
        if t.status in {"doing", "done"} and any(
            by_key[n].status != "done" for n in t.needs
        ):
            raise ValueError(f"{t.key}: dependencia sin cerrar")
    return by_key


def ready(tickets: dict[str, Ticket]) -> list[Ticket]:
    eligible = [
        t
        for t in tickets.values()
        if t.status == "todo" and all(tickets[n].status == "done" for n in t.needs)
    ]
    return sorted(eligible, key=lambda t: (t.priority, t.key))


def render(tickets: dict[str, Ticket]) -> str:
    counts = Counter(t.status for t in tickets.values())
    queue = {t.key for t in ready(tickets)}
    lines = [
        "# OpenFreqBench · tablero de ejecución",
        "",
        "[Arquitectura y plan](PLAN.md) · [Instrucciones Luna](../../AGENTS.md)",
        "",
        f"**{len(tickets)} tickets** · {counts['done']} cerrados · {counts['doing']} en curso · "
        f"{len(queue)} listos · {counts['todo'] - len(queue)} en espera · "
        f"{counts['blocked']} bloqueados.",
        "",
        "Elige un ticket listo por agente. Verifica las rutas de escritura antes de paralelizar. "
        "P0 cubre validez y contratos, P1 el piloto y P2 ampliaciones. "
        "La condición de listo solo depende del grafo. Las decisiones externas siguen pendientes.",
        "",
        "Desde la raíz usa `python scripts/next_tickets.py --ready`. "
        "Tras actualizar un ticket regenera el índice con `python scripts/next_tickets.py --write`. "
        "Comprueba coherencia con `python scripts/next_tickets.py --check`.",
        "",
        "| ID | Objetivo | Prioridad | Agente | Estado | Depende de |",
        "|---|---|---|---|---|---|",
    ]
    for key, t in sorted(tickets.items()):
        state = "Listo" if key in queue else STATES[t.status]
        needs = ", ".join(n.removeprefix("NEXT-") for n in t.needs) or "—"
        title = t.title.replace("|", "&#124;")
        lines.append(
            f"| [{key}](tickets/{key}.md) | {title} | {t.priority} | "
            f"`{t.agent}` | {state} | {needs} |",
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for flag in ("check", "write", "ready"):
        group.add_argument("--" + flag, action="store_true")
    args = parser.parse_args()
    agents = {p.stem for p in (ROOT / ".codex/agents").glob("luna_*.toml")}
    try:
        paths = sorted((BOARD / "tickets").glob("*.md"))
        tickets = validate([read_ticket(p, agents) for p in paths])
    except (ValueError, yaml.YAMLError) as error:
        parser.error(str(error))
    if args.ready:
        for t in ready(tickets):
            print(f"{t.priority} {t.key} {t.agent}  {t.title}")
        return
    index = BOARD / "README.md"
    content = render(tickets)
    if args.write:
        index.write_text(content, encoding="utf-8")
    elif not index.is_file() or index.read_text(encoding="utf-8") != content:
        parser.error(
            "Índice desactualizado. Ejecuta python scripts/next_tickets.py --write",
        )
    print(f"{len(tickets)} tickets, {len(ready(tickets))} listos.")


if __name__ == "__main__":
    main()
