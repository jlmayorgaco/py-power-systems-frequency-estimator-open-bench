---
id: NEXT-004
status: done
priority: P0
agent: luna_engine
depends_on: [NEXT-002, NEXT-003, NEXT-005]
---

# NEXT-004 Ejecutar métodos emparejados por semilla

## Objetivo

Introducir el caso de uso que comparte una señal por semilla sin pasar la referencia al método.

## Alcance

Crear `src/openfreqbench/application/paired.py`, `src/openfreqbench/application/__init__.py`, `src/openfreqbench/runners/paired.py`, `examples/paired_ibr.py` y sus pruebas. Conectar `src/openfreqbench/scenarios/registry.py`. Conservar los runners históricos.

## Trabajo

1. Definir puertos estructurales y tipos inmutables. Construir una instancia por identidad y semilla.
2. Aplicar el calendario existente y derivar una huella de tiempo y tensión.
3. Puntuar la misma rejilla en orden directo e inverso y contrastar RMSE manualmente.

## Aceptación

- [x] Hay una única generación por semilla y cada método recibe los mismos escalares.
- [x] El orden de métodos no cambia las métricas ni la traza.
- [x] La ejecución rechaza esqueletos, nominal incompatible, semilla duplicada y eventos sin declarar.

## Verificación

`python -m pytest -q tests/unit/application/test_paired.py tests/integration/test_paired_ibr.py`

## Evidencia

23 pruebas aprobadas. Se verifican dos métodos de Q1. El alcance inicial es escalar y monofásico.
