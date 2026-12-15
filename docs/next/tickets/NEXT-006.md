---
id: NEXT-006
status: done
priority: P0
agent: luna_review
depends_on: [NEXT-001]
---

# NEXT-006 Verificar la CLI, las semillas y el control de 50 Hz

## Objetivo

Ejercer las interfaces instaladas de Q1 y detectar cambios en la frecuencia nominal o la procedencia de las semillas.

## Alcance

Editar solo `tests/integration/test_cli_run.py`, `tests/integration/test_scenario_method_runner.py` y `tests/unit/scenarios/test_g1_e1_pure_50hz.py`.

## Trabajo

1. Usar un directorio temporal y leer el resultado persistido del comando.
2. Comparar la secuencia y su huella contra SeedSchedule con semilla maestra 17.
3. Comprobar ciclos y tensión contra un control independiente de 50 Hz.

## Aceptación

- [x] El ejemplo de CLI conserva dos semillas y métricas.
- [x] Las tres trazas del runner siguen el calendario esperado.
- [x] La referencia de 50 Hz no puede pasar con una señal de 60 Hz.

## Verificación

`python -m pytest -q tests/integration/test_cli_run.py tests/integration/test_scenario_method_runner.py tests/unit/scenarios/test_g1_e1_pure_50hz.py`

## Evidencia

5 pruebas aprobadas, incluidos el informe persistido y la reproducción de semillas.
