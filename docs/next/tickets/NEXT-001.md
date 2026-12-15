---
id: NEXT-001
status: done
priority: P0
agent: luna_review
depends_on: []
---

# NEXT-001 Restablecer el contrato de escenarios y del ejemplo rápido

## Objetivo

Permitir la colección de pytest y distinguir señales implementadas, fuentes externas y clases pendientes.

## Alcance

Modificar `tests/unit/scenarios/test_scaffold_scenarios.py` y `examples/quick_smoke.yaml`. Consultar el registro de escenarios. Excluir cambios de algoritmos.

## Trabajo

1. Usar `ChamorroFaultScenario` y crear en tmp_path una reproducción CSV pequeña.
2. Exigir datos reales a generadores implementados, excepciones específicas a esqueletos y rechazo claro de archivos ausentes.
3. Alinear el ID del ejemplo a `G1_E1_1_Pure_60Hz`.

## Aceptación

- [x] La colección completa funciona sin exclusiones.
- [x] La reproducción sintética conserva tiempo y canal. Una ruta inexistente falla.
- [x] Se verifican las dimensiones, finitud, configuración y registro de escenarios.

## Verificación

`python -m pytest -q tests/unit/scenarios/test_scaffold_scenarios.py`

## Evidencia

87 pruebas aprobadas en el entorno local. El ejemplo rápido conserva su tamaño y parámetros.
