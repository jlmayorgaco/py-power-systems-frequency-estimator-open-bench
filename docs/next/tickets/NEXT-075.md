---
id: NEXT-075
status: done
priority: P1
agent: luna_engine
depends_on: [NEXT-001, NEXT-005]
---

# NEXT-075 Reparar lectura y descubrimiento de la CLI de suites

## Objetivo

Mantener utilizables `ofb run`, `list` y `analyze` con el esquema real de las suites anteriores.

## Alcance

Solo `src/openfreqbench/cli/commands/{run,analyze,list_items}.py` y `tests/integration/test_legacy_cli.py`. Sin cambios en la nueva CLI de estudios o los registros.

## Trabajo

1. Usar el registro para distinguir implementaciones sin instanciar estimadores.
2. Decodificar métricas anidadas, conservar soporte del formato antiguo y no mezclar escenarios al interpretar comparaciones.
3. Evitar escrituras y diálogos en dry-run. Dar diagnósticos si faltan entradas.

## Aceptación

- [x] Una suite corta se puede ejecutar y analizar con valores numéricos y la identidad correcta.
- [x] `list` no ejecuta estimadores y el dry-run no crea salidas.

## Verificación

`python -m pytest -q tests/integration/test_legacy_cli.py tests/integration/test_cli_run.py`

## Evidencia

6 pruebas correctas en `tests/integration/test_legacy_cli.py` y `tests/integration/test_cli_run.py`. Descubrimiento sin instancias, plan sin escrituras y clasificación por escenario. Los formatos antiguos sin identidad usan el nombre de la carpeta. Solo usar la clasificación con métricas que se minimizan.
