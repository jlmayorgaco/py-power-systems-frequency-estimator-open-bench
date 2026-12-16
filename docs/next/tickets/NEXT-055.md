---
id: NEXT-055
status: done
priority: P2
agent: luna_science
depends_on: [NEXT-023, NEXT-028]
---

# NEXT-055 Alinear fasores y tasas de reporte de referencia

## Objetivo

Añadir un perfil sintético fasorial con tiempo representado y frecuencia de reporte definidos. Preparar evidencia para PMU.

## Alcance

Leer `src/openfreqbench/metrics/tve.py`. Crear `src/openfreqbench/application/phasors.py` y `tests/unit/application/test_phasors.py`. Excluir instrumentos reales y certificación.

## Trabajo

1. Documentar complejo RMS, base, convención de fase, unidades y sincronización de canales.
2. Alinear referencia y reporte por marca de tiempo explícita. Separar demora de disponibilidad e instante representado.
3. Retornar TVE porcentual, FE en Hz y RFE en Hz/s únicamente donde hay referencia, estimación y máscara comparables.

## Aceptación

- [x] Fasores idénticos producen 0 % y una amplitud multiplicada por 1,01 con igual fase produce 1 %.
- [x] Referencia de módulo nulo y reporte ausente producen estado explícito.
- [x] Una traza retrasada no se realinea optimizando sobre la señal de prueba.

## Verificación

`python -m pytest -q tests/unit/application/test_phasors.py`

## Evidencia

Siete pruebas de fasor RMS, base y reloj comprueban TVE, FE y RFE con máscaras. La disponibilidad se separa del tiempo representado y se rechaza la realineación a posteriori.
