---
id: NEXT-032
status: done
priority: P1
agent: luna_evidence
depends_on: [NEXT-031]
---

# NEXT-032 Comparación visual de EKF y ZCD

## Objetivo
Preparar una figura comparativa de las estimaciones EKF y ZCD sobre una misma traza. El lector debe identificar la referencia, los errores y los intervalos donde cada método ofrece resultados válidos. La comparación debe permitir reconocer diferencias durante el transitorio y comprobar si cada método vuelve a entregar estimaciones válidas después del evento.

## Alcance
Leer `src/openfreqbench/plotting/ibr_fault.py` y `src/openfreqbench/plotting/scenario_plots.py`. Escribir en `src/openfreqbench/plotting/estimator_comparison.py` y `tests/unit/plotting/test_estimator_comparison.py`. Usar trazas guardadas con sus máscaras de validez. Excluir ajustes de parámetros y cambios en los estimadores.

## Trabajo
1. Validar que las series compartan la base temporal y las unidades.
2. Mostrar referencia y estimaciones en un panel, con errores en otro panel alineado.
3. Representar muestras inválidas como huecos y documentar la convención en la leyenda.

## Aceptación
- [x] Cada método conserva su máscara y los errores se calculan solo donde hay datos válidos.
- [x] La figura identifica métodos, unidades y referencia.
- [x] Una prueba con tiempos incompatibles confirma que se rechaza la comparación.

## Verificación
`python -m pytest tests/unit/plotting/test_estimator_comparison.py`

## Evidencia

Tres controles comprueban máscara por método, errores válidos, rechazo de relojes incompatibles y vectores no finitos. Se renderizó la realización 2684470948.
