---
id: NEXT-010
status: done
priority: P0
agent: luna_science
depends_on: [NEXT-003]
---
# NEXT-010 Diagnóstico de faltantes en Prony

## Objetivo

Definir cómo registrar y agregar las salidas ausentes de Prony y diagnosticar el caso extremo histórico de P03. Asegurar que una serie sin valores finitos no produzca una cifra de rendimiento aparentemente válida.

## Alcance

Leer `src/openfreqbench/estimators/monophasic/f5_parametric/prony.py`, `docs/next/PLAN.md` y los contratos de evaluación disponibles en `src/openfreqbench/metrics/`. Escribir pruebas en `tests/regression/test_prony_missing.py` y trazas sintéticas en `tests/fixtures/prony/`. Excluir la implementación de Prony, la activación del esqueleto y los cambios al artículo P03.

## Trabajo

1. Identificar la forma en que se representan excepciones, valores no finitos y muestras inválidas.
2. Construir trazas sintéticas de cobertura completa, parcial y nula, con sus referencias.
3. Comprobar el tratamiento de ventanas sin cobertura y conservar los motivos de fallo.
4. Documentar la evidencia necesaria para reproducir la regresión histórica y distinguirla de las trazas sintéticas.

## Aceptación

- [x] Una ventana sin muestras válidas conserva el estado de falta de cobertura y carece de RMSE.
- [x] Una ventana parcial informa el número de muestras válidas y esperadas.
- [x] La contraprueba detecta una agregación que convierta faltantes en ceros.
- [x] Los casos sintéticos se ejecutan sin P03 y no presentan el esqueleto como método operativo.

## Verificación

Ejecutar `python -m pytest tests/regression/test_prony_missing.py` después de crear las pruebas de cobertura.

## Evidencia

Seis pruebas de cobertura completa, parcial, ausente y referencia no finita con trazas sintéticas. La contraprueba impide mezclar faltantes y ceros. Prony permanece sin implementación operativa.
