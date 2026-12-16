---
id: NEXT-069
status: done
priority: P1
agent: luna_science
depends_on: [NEXT-029, NEXT-015, NEXT-058]
---

# NEXT-069 Separar ajustes por objetivo y reproducción seleccionada

## Objetivo

Preservar los dos objetivos de la matriz histórica con ensayos, parámetros y trazas claramente diferenciados.

## Alcance

Crear `src/openfreqbench/application/tuning_matrix.py` y `tests/integration/test_tuning_matrix.py`. Consultar `full_mc_tuning_matrix.py`, `journal-paper-replay.yaml` y `tuning_trace_plots.py` de P03.

## Trabajo

1. Separar m1 y m5 con unidades, presupuesto, regla de desempate, semillas de ajuste y evaluación intacta.
2. Guardar la búsqueda, selección, identidad de pesos y política default, fixed, artifact_tuned u oracle. Evitar que el oráculo participe en el contraste confirmatorio.
3. Registrar capture_signals y exigir identificación nueva para una reconstrucción si faltan las trazas.

## Aceptación

- [x] Dos objetivos con óptimos distintos conservan parámetros e identidades independientes.
- [x] La coincidencia de semillas de ajuste y prueba bloquea confirmación.
- [x] La ausencia del artefacto no se sustituye por parámetros predeterminados.

## Verificación

`python -m pytest -q tests/integration/test_tuning_matrix.py`

## Evidencia

Cinco pruebas cubren búsquedas independientes, semillas disjuntas, ausencia de artefactos, separación del oráculo y procedencia de trazas reconstruidas.
