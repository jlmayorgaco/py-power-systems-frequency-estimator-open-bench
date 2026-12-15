---
id: NEXT-003
status: done
priority: P0
agent: luna_science
depends_on: []
---

# NEXT-003 Medir ventanas de evento con cobertura explícita

## Objetivo

Eliminar ceros artificiales cuando no hay datos y usar la frecuencia nominal del caso.

## Alcance

Crear `src/openfreqbench/metrics/event_windows.py` y `tests/unit/metrics/test_event_windows.py`. No modificar las funciones históricas de frecuencia.

## Trabajo

1. Construir ventanas semiabiertas y convertir tiempo a índices en la rejilla desde cero.
2. Combinar máscara y finitud. Guardar cantidades y estado antes de calcular error.
3. Probar sesgo conocido y un evento no alineado.

## Aceptación

- [x] Un ciclo alineado a 10 kHz contiene 167 puntos a 60 Hz y 200 a 50 Hz.
- [x] Un NaN, una referencia ausente y una traza corta dan estados explícitos y métricas nulas.
- [x] El error idénticamente nulo en una ventana completa vale cero.

## Verificación

`python -m pytest -q tests/unit/metrics/test_event_windows.py`

## Evidencia

30 pruebas aprobadas. Política estricta de cobertura completa, sin interpolación.
