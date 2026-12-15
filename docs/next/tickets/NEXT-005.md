---
id: NEXT-005
status: done
priority: P0
agent: luna_engine
depends_on: []
---

# NEXT-005 Distinguir esqueletos de estimadores disponibles

## Objetivo

Hacer explícito qué entradas del registro lanzan NotImplementedError y mantener sus contratos de metadatos.

## Alcance

Editar `src/openfreqbench/estimators/registry.py` y solo `tests/unit/estimators/test_base_interfaces.py` y `tests/unit/estimators/test_scaffold_estimators.py`. Mantener las ediciones previas de la lista y los algoritmos.

## Trabajo

1. Añadir `EstimatorRegistry.is_scaffold(name)` por clase registrada.
2. Exigir excepciones de update y run en los 12 esqueletos.
3. Conservar las comprobaciones de ejecución y metadatos de los demás.

## Aceptación

- [x] La clasificación coincide con las clases pendientes y evita falsos positivos para LKF, CKF y Adaptive_EKF.
- [x] Un nombre desconocido lanza KeyError.
- [x] El registro conserva la API de descubrimiento.

## Verificación

`python -m pytest -q tests/unit/estimators/test_base_interfaces.py tests/unit/estimators/test_scaffold_estimators.py`

## Evidencia

250 pruebas aprobadas. La clasificación no implica validación metrológica. PyTorch no estaba instalado en el entorno Q1.
