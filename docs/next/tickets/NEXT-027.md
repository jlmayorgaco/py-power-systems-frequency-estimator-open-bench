---
id: NEXT-027
status: done
priority: P1
agent: luna_science
depends_on: [NEXT-003]
---
# NEXT-027 Distribución y colas del error

## Objetivo
Resumir la distribución del error de frecuencia por ventana y ensayo para distinguir sesgo, errores extremos y riesgo de cola. Las cifras deben permitir reconstruir qué muestras entraron en cada cálculo.

## Alcance
Leer `src/openfreqbench/metrics/event_windows.py` y `src/openfreqbench/stats/aggregate.py`. Escribir `src/openfreqbench/metrics/error_distribution.py` y `tests/unit/metrics/test_error_distribution.py`. Excluir cambios a reportes y reglas de comparación.

## Trabajo
1. Definir error firmado como estimación menos referencia y aplicar las máscaras de validez.
2. Calcular sesgo firmado, percentiles 95, 99 y 99,5 del error absoluto y máximo absoluto observado.
3. Definir CVaR sobre la cola del error absoluto con nivel explícito y documentar el tratamiento de empates.
4. Devolver conteos y estado cuando falten muestras suficientes para una cifra interpretable.

## Aceptación
- [x] Para errores de -2, 0 y 4 Hz el sesgo es 2/3 Hz y el máximo absoluto es 4 Hz.
- [x] Los percentiles respetan su orden y el máximo conserva el extremo real.
- [x] Una ventana sin referencias finitas no produce ceros ni percentiles válidos.

## Verificación
Ejecutar `python -m pytest tests/unit/metrics/test_error_distribution.py`.

## Evidencia

Cinco pruebas de sesgo, percentiles, CVaR, máximo y máscara. Una ventana sin referencia permanece sin puntuación.
