---
id: NEXT-045
status: done
priority: P0
agent: luna_science
depends_on: [NEXT-005]
---
# NEXT-045 Validación del piloto EKF

## Objetivo

Preparar una ficha verificable de EKF_Freq para escalones positivos y negativos. Delimitar su comportamiento local y las diferencias conocidas respecto al método de P03.

## Alcance

Leer `src/openfreqbench/estimators/monophasic/f1_kalman/ekf_freq.py` y `src/openfreqbench/scenarios/g2/e1_freq_step.py`. Escribir la ficha en `docs/next/validation/ekf_freq.md` y pruebas en `tests/regression/test_ekf_freq_pilot.py`. Excluir cambios al artículo P03 y ajustes automáticos del filtro.

## Trabajo

1. Registrar estado, unidades, parámetros y condiciones iniciales.
2. Generar escalones de ambos signos con frecuencia verdadera derivada de la fase.
3. Medir error estacionario, transitorio y cobertura después del arranque.
4. Comparar procedencia y ecuaciones con la referencia disponible de P03.
5. Reproducir el residuo de `MOTOR.md` entre 0,4 y 0,5 s con la semilla 2684470948. Aislar seguimiento de amplitud, fase inicial, ruido y parámetros q/r. Usar una senoide limpia y mantener los ajustes fuera del conjunto confirmatorio.

## Aceptación

- [x] Documentar resultados para ambos signos y las ventanas evaluadas.
- [x] Verificar que una salida nominal constante falla ante ambos escalones.
- [x] Identificar diferencias de implementación y evidencia pendiente.
- [x] Registrar el error prefalla y la causa demostrada o las hipótesis descartadas. Un cambio de algoritmo exige versión nueva y repetir paridad con el núcleo nativo.

## Verificación

Ejecutar `python -m pytest tests/regression/test_ekf_freq_pilot.py` tras crear las pruebas.

## Evidencia

5 pruebas del piloto en tests/regression/test_ekf_freq_pilot.py. En la semilla 2684470948 el RMSE prefalla fue 1,148184 Hz, 1,147776 sin ruido. La ficha reproduce las sensibilidades a amplitud y q/r, y distingue el EKF de P03. Sin ajustes al estimador.
