---
id: NEXT-068
status: done
priority: P1
agent: luna_evidence
depends_on: [NEXT-025, NEXT-035, NEXT-054, NEXT-058]
---

# NEXT-068 Reproducir mapas y análisis de sensibilidad de P03

## Objetivo

Conectar las tablas científicas con análisis de fallos, mapa escenario por método y sensibilidad a una decisión de evaluación.

## Alcance

Crear `src/openfreqbench/reports/sensitivity.py` y `tests/integration/test_sensitivity_report.py`. Referencias P03 `scientific.py`, `reports.py` y `advanced_benchmark_analysis.py`.

## Trabajo

1. Construir una tabla larga por perfil, escenario, severidad, método y ventana con cobertura, fallos e intervalos pareados. Registrar exclusiones por política.
2. Generar mapa de RMSE, cambios de orden por regla y contraste IBR frente a controles compatibles. Separar efectos descriptivos y confirmatorios.
3. Enlazar resumen HTML y celdas CSV con hipótesis, semillas y diferencias pareadas. Suprimir clasificación con cobertura insuficiente según protocolo.

## Aceptación

- [x] Una celda sin datos se distingue de cero. Un ejemplo con inversión de orden aparece en las dos reglas.
- [x] Un cambio exclusivo de protocolo recalcula solo derivados. Un hash de predicción distinto impide atribuir el cambio a la regla.
- [x] Las conclusiones no mezclan modelos con pesos desconocidos ni ensayos de ajuste.

## Verificación

`python -m pytest -q tests/integration/test_sensitivity_report.py`

## Evidencia

Seis pruebas comprueban huecos, inversión de orden, identidad de predicciones, políticas de pesos, exclusiones y enlaces entre tablas y resumen. Compatibilidad de escenarios declarada en origen.
