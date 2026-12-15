---
id: NEXT-023
status: doing
priority: P1
agent: luna_engine
depends_on: [NEXT-022]
---
# NEXT-023 Tiempos de disponibilidad y plazos

## Objetivo

Representar el instante al que corresponde una estimación y el instante en que puede entregarse. Evaluar el cumplimiento de plazos con el presupuesto de futuro declarado y conservar las infracciones.

## Alcance

Leer `src/openfreqbench/validation/causality.py` y los contratos de predicción de `EvaluationProtocol`. Escribir `src/openfreqbench/metrics/availability.py` y `tests/unit/metrics/test_availability.py`. Excluir mediciones de CPU y cambios de algoritmos.

## Trabajo

1. Definir tiempo de referencia, disponibilidad y plazo en segundos.
2. Calcular el retardo por salida usando la cadencia y el soporte temporal declarados.
3. Clasificar plazos cumplidos, incumplidos y salidas sin información temporal.
4. Devolver conteos y retardos sin ocultar datos ausentes.

## Aceptación

- [ ] Una salida referida a 10 ms y disponible a 13 ms tiene 3 ms de retardo.
- [ ] Con plazo de 2 ms esa salida incumple el plazo.
- [ ] Una disponibilidad ausente queda sin clasificar y no cuenta como cumplimiento.

## Verificación

Ejecutar `python -m pytest tests/unit/metrics/test_availability.py` después de implementar las pruebas indicadas.

## Evidencia

Pendiente.
