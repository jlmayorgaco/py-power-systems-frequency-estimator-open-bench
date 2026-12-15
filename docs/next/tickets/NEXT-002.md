---
id: NEXT-002
status: done
priority: P0
agent: luna_science
depends_on: []
---

# NEXT-002 Crear una falla IBR con referencia física coherente

## Objetivo

Aislar el error de P03 con un escenario nuevo definido por una sola ley de fase.

## Alcance

Crear `src/openfreqbench/scenarios/g4/ibr_fault_v1.py` y `tests/unit/scenarios/test_ibr_fault_v1.py`. Preservar `IBR_MultiEvent`. Ver PLAN `6.1`.

## Trabajo

1. Implementar escalón y rampa mutuamente excluyentes.
2. Integrar fase analíticamente con salto, amplitud, continua exponencial y ruido reproducible.
3. Comprobar derivadas lejos de discontinuidades, entradas inválidas y semilla.

## Aceptación

- [x] La rampa por defecto termina en 58 Hz, el escalón usa la frecuencia final indicada.
- [x] Parámetros de los dos modos mezclados producen ValueError.
- [x] Se reproduce la entrada al repetir semilla y se conserva el caso de 50 Hz.

## Verificación

`python -m pytest -q tests/unit/scenarios/test_ibr_fault_v1.py`

## Evidencia

25 pruebas aprobadas. Versión simplificada sin modulación, armónicos ni impulsos.
