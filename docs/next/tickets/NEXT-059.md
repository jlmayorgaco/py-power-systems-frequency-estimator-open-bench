---
id: NEXT-059
status: done
priority: P0
agent: luna_science
depends_on: [NEXT-005]
---

# NEXT-059 Inventariar métodos, métricas y escenarios de P03

## Objetivo

Crear un mapa de equivalencias explícito para controlar la migración científica y evitar asociar algoritmos solo por nombre.

## Alcance

Consultar P03 en modo lectura y Q1. Crear `docs/next/P03-CATALOGO.md`, sin copiar implementaciones ni cambiar registros.

## Trabajo

1. Recorrer las 18 entradas activas y las experimentales y definir estado de correspondencia local.
2. Conciliar los escenarios y métricas por familia con claves y unidades.

## Aceptación

- [x] Enumerar las 32 entradas de escenario, 36 índices más auxiliar y 18 métodos activos.
- [x] Diferenciar equivalencias pendientes, bloqueos y casos sin implementación.

## Verificación

`python -m pytest -q tests/unit/test_next_tickets.py`

## Evidencia

`docs/next/P03-CATALOGO.md` contrastado con el inventario de entorno de `d5abb98`. Presentes los 18 + 12 IDs de método, 32 escenarios y 37 campos. Control del tablero incluido en las 49 pruebas superadas. La equivalencia científica queda pendiente.
